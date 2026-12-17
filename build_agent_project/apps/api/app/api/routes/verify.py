"""验收执行：按用户用例逐条跑草稿，SSE 回传过程。"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.threads import STREAM_MODES, _iter_sse, sse
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import SessionLocal, get_session
from app.models.agent import Agent, AgentVersion
from app.models.verification import VerificationCase, VerificationRun
from app.schemas.verify import VerifyRequest
from app.services.runtime_manager import start_runtime
from app.services.verify_review import judge_case

router = APIRouter(tags=["verify"])

Session = Annotated[AsyncSession, Depends(get_session)]


def _parse(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


async def _case_events(
    client: httpx.AsyncClient,
    base_url: str,
    thread_id: str,
    body: dict[str, Any],
    result: dict[str, Any],
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    url = f"{base_url}/threads/{thread_id}/runs/stream"
    async with client.stream("POST", url, json=body) as resp:
        if resp.status_code >= 400:
            detail = (await resp.aread()).decode(errors="replace")
            result["status"] = "error"
            result["error"] = detail[:500]
            yield "error", {"code": "RUNTIME_UNAVAILABLE", "message": detail[:500]}
            return
        async for event, raw in _iter_sse(resp):
            data = _parse(raw)
            if event == "metadata":
                if isinstance(data, dict):
                    result["run_id"] = data.get("run_id")
                continue
            if event == "messages" and isinstance(data, list) and data:
                chunk = data[0] if isinstance(data[0], dict) else {}
                content = chunk.get("content")
                if isinstance(content, str) and content:
                    result["reply"] += content
                calls = chunk.get("tool_calls")
                if isinstance(calls, list):
                    for call in calls:
                        if isinstance(call, dict) and call.get("name"):
                            result["tools"].append(str(call["name"]))
                yield "messages", {
                    "content": content if isinstance(content, str) else "",
                    "tool_calls": [
                        call.get("name")
                        for call in (calls if isinstance(calls, list) else [])
                        if isinstance(call, dict)
                    ],
                }
            elif event == "updates" and isinstance(data, dict):
                result["nodes"].extend(str(key) for key in data)
                yield "updates", {"nodes": list(data.keys())}
            elif event == "tasks" and isinstance(data, dict):
                if data.get("error"):
                    result["status"] = "error"
                    result["error"] = str(data.get("error"))
                yield "tasks", {
                    "name": data.get("name"),
                    "status": "error" if data.get("error") else "done",
                }
            elif event == "values":
                interrupted = isinstance(data, dict) and "__interrupt__" in data
                if interrupted:
                    result["status"] = "interrupted"
                yield "values", {"interrupt": interrupted}
            elif event == "custom":
                yield "custom", {"data": data}
            elif event == "error":
                result["status"] = "error"
                message = data.get("message") if isinstance(data, dict) else str(data)
                result["error"] = message
                yield "error", {"code": "BUILDER_ERROR", "message": message}


async def _verify_stream(
    runtime_base: str,
    agent_id: uuid.UUID,
    version_id: uuid.UUID,
    cases: list[dict[str, Any]],
) -> AsyncIterator[str]:
    settings = get_settings()
    summaries: list[dict[str, Any]] = []
    yield sse("verify_started", {"total": len(cases), "base_url": runtime_base})

    async with httpx.AsyncClient(timeout=None) as client:
        for index, case in enumerate(cases):
            scenario = str(case.get("scenario") or f"用例 {index + 1}")
            content = str(case.get("input") or "")
            yield sse(
                "case_started",
                {"index": index, "scenario": scenario, "input": content},
            )

            result: dict[str, Any] = {
                "status": "success",
                "reply": "",
                "tools": [],
                "nodes": [],
                "error": None,
                "run_id": None,
            }

            try:
                resp = await client.post(f"{runtime_base}/threads", json={})
                if resp.status_code >= 400:
                    result["status"] = "error"
                    result["error"] = f"thread create {resp.status_code}"
                else:
                    thread_id = resp.json().get("thread_id")
                    body = {
                        "assistant_id": settings.aegra_graph_id,
                        "stream_mode": STREAM_MODES,
                        "input": {"messages": [{"role": "user", "content": content}]},
                    }
                    async with asyncio.timeout(settings.verify_case_timeout):
                        async for event, data in _case_events(
                            client, runtime_base, str(thread_id), body, result
                        ):
                            yield sse("case_event", {"index": index, **data, "event": event})
            except TimeoutError:
                result["status"] = "error"
                result["error"] = f"case timeout after {settings.verify_case_timeout}s"
                yield sse(
                    "case_event",
                    {
                        "index": index,
                        "event": "error",
                        "code": "TIMEOUT",
                        "message": result["error"],
                    },
                )
            except httpx.HTTPError as exc:
                result["status"] = "error"
                result["error"] = str(exc)
                yield sse(
                    "case_event",
                    {"index": index, "event": "error", "code": "RUNTIME", "message": str(exc)},
                )

            judgment = judge_case(case, result)
            summary = {
                "index": index,
                "scenario": scenario,
                "input": content,
                "expect": case.get("expect") or {},
                **result,
                **judgment,
            }
            summaries.append(summary)
            yield sse("case_done", summary)

    run_id: str | None = None
    async with SessionLocal() as session:
        passed = sum(1 for item in summaries if item.get("passed") is True)
        failed = sum(1 for item in summaries if item.get("passed") is False)
        unknown = sum(1 for item in summaries if item.get("passed") is None)
        run = VerificationRun(
            agent_id=agent_id,
            agent_version_id=version_id,
            total=len(summaries),
            passed=passed,
            failed=failed,
            unknown=unknown,
            summary={"cases": summaries},
        )
        session.add(run)
        await session.flush()
        for item in summaries:
            session.add(
                VerificationCase(
                    run_id=run.id,
                    scenario=str(item.get("scenario") or ""),
                    input=str(item.get("input") or ""),
                    expect=item.get("expect") or {},
                    actual={
                        "status": item.get("status"),
                        "reply": item.get("reply"),
                        "tools": item.get("tools"),
                        "nodes": item.get("nodes"),
                        "error": item.get("error"),
                        "run_id": item.get("run_id"),
                    },
                    passed=item.get("passed"),
                    reasons=item.get("reasons") or [],
                )
            )
        await session.commit()
        run_id = str(run.id)

    yield sse(
        "verify_done",
        {
            "run_id": run_id,
            "total": len(cases),
            "passed": passed,
            "failed": failed,
            "unknown": unknown,
            "cases": summaries,
        },
    )


@router.post("/agents/{agent_id}/verify/stream")
async def verify_stream(
    agent_id: uuid.UUID, payload: VerifyRequest, session: Session
) -> StreamingResponse:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)

    if payload.version_id:
        try:
            version_id = uuid.UUID(payload.version_id)
        except ValueError as exc:
            raise AppError("VALIDATION_ERROR", "invalid version_id", status_code=400) from exc
        version = await session.get(AgentVersion, version_id)
        if version is None or version.agent_id != agent_id:
            raise AppError("NOT_FOUND", "version not found for this agent", status_code=404)
    else:
        version = await session.scalar(
            select(AgentVersion)
            .where(
                AgentVersion.agent_id == agent_id,
                AgentVersion.image_digest.is_not(None),
            )
            .order_by(AgentVersion.number.desc())
            .limit(1)
        )

    if version is None or version.image_digest is None:
        raise AppError(
            "CONFLICT",
            "BUILD_REQUIRED: no built version; click Build first",
            status_code=409,
        )

    runtime = await start_runtime(session, version, "draft")
    cases = [case.model_dump() for case in payload.cases]
    return StreamingResponse(
        _verify_stream(runtime.base_url, agent_id, version.id, cases),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/agents/{agent_id}/verifications")
async def list_verifications(
    agent_id: uuid.UUID, session: Session, limit: int = 20
) -> dict[str, Any]:
    rows = (
        await session.scalars(
            select(VerificationRun)
            .where(VerificationRun.agent_id == agent_id)
            .order_by(VerificationRun.created_at.desc())
            .limit(min(max(limit, 1), 100))
        )
    ).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "agent_version_id": str(row.agent_version_id) if row.agent_version_id else None,
                "total": row.total,
                "passed": row.passed,
                "failed": row.failed,
                "unknown": row.unknown,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.get("/verifications/{run_id}")
async def get_verification(run_id: uuid.UUID, session: Session) -> dict[str, Any]:
    run = await session.get(VerificationRun, run_id)
    if run is None:
        raise AppError("NOT_FOUND", "verification run not found", status_code=404)
    cases = (
        await session.scalars(
            select(VerificationCase)
            .where(VerificationCase.run_id == run.id)
            .order_by(VerificationCase.created_at.asc())
        )
    ).all()
    return {
        "id": str(run.id),
        "total": run.total,
        "passed": run.passed,
        "failed": run.failed,
        "unknown": run.unknown,
        "created_at": run.created_at.isoformat(),
        "cases": [
            {
                "scenario": case.scenario,
                "input": case.input,
                "expect": case.expect,
                "actual": case.actual,
                "passed": case.passed,
                "reasons": case.reasons,
            }
            for case in cases
        ],
    }
