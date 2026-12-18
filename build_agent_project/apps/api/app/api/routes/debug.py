"""草稿调试：用最近一次 Build 的版本起 draft 运行时，支持多轮与 HITL resume。"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.threads import STREAM_MODES, _iter_sse, _map_frame, sse
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent, AgentVersion
from app.schemas.debug import (
    DebugResumeRequest,
    DebugRunRequest,
    SelfTestEventsIn,
)
from app.services.runtime_manager import start_runtime

router = APIRouter(tags=["debug"])

Session = Annotated[AsyncSession, Depends(get_session)]

# Builder 自测上报的结构化 SSE 事件（按 agent 保留最近几次，供调试抽屉读取）。
# 单进程内存存储即可满足当前控制面形态；刷新页面不会丢，进程重启后回退为空。
_SELFTEST_RUNS: dict[str, list[dict[str, Any]]] = {}
_SELFTEST_LOCK = asyncio.Lock()
_MAX_SELFTEST_RUNS = 5
_MAX_SELFTEST_EVENTS = 6000


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _resolve_version(
    session: AsyncSession, agent_id: uuid.UUID, version_id: str | None
) -> AgentVersion:
    if version_id:
        try:
            parsed = uuid.UUID(version_id)
        except ValueError as exc:
            raise AppError("VALIDATION_ERROR", "invalid version_id", status_code=400) from exc
        version = await session.get(AgentVersion, parsed)
        if version is None or version.agent_id != agent_id:
            raise AppError("NOT_FOUND", "version not found for this agent", status_code=404)
        return version
    version = await session.scalar(
        select(AgentVersion)
        .where(
            AgentVersion.agent_id == agent_id,
            AgentVersion.image_digest.is_not(None),
        )
        .order_by(AgentVersion.number.desc())
        .limit(1)
    )
    if version is None:
        raise AppError("CONFLICT", "no built draft yet; click Build first", status_code=409)
    return version


async def _debug_stream(
    base_url: str,
    aegra_thread_id: str,
    body: dict[str, Any],
    version_id: str,
) -> AsyncIterator[str]:
    run_id: str | None = None
    interrupted = False
    status = "success"
    url = f"{base_url}/threads/{aegra_thread_id}/runs/stream"

    try:
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("POST", url, json=body) as resp:
                if resp.status_code >= 400:
                    detail = (await resp.aread()).decode(errors="replace")
                    yield sse(
                        "error",
                        {"code": "RUNTIME_UNAVAILABLE", "message": detail[:400]},
                    )
                    return
                async for event, raw in _iter_sse(resp):
                    if event == "metadata":
                        run_id = (_parse(raw) or {}).get("run_id")
                        yield sse(
                            "metadata",
                            {
                                "run_id": run_id,
                                "thread_id": aegra_thread_id,
                                "version_id": version_id,
                                "debug": True,
                            },
                        )
                        continue
                    if "__interrupt__" in raw:
                        interrupted = True
                    for frame in _map_frame(event, raw):
                        yield frame
        if interrupted:
            status = "interrupted"
        yield sse("done", {"run_id": run_id, "status": status, "debug": True})
    except httpx.HTTPError as exc:
        yield sse("error", {"code": "RUNTIME_UNAVAILABLE", "message": str(exc)})


def _parse(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


@router.post("/agents/{agent_id}/debug/selftest/events")
async def record_selftest_events(
    agent_id: uuid.UUID, payload: SelfTestEventsIn
) -> dict[str, Any]:
    """Builder 自测脚本上报真实 Aegra SSE 事件（结构化，不再解析 shell stdout）。"""
    key = str(agent_id)
    async with _SELFTEST_LOCK:
        runs = _SELFTEST_RUNS.setdefault(key, [])
        run_id = payload.run_id or (runs[-1]["id"] if runs else str(uuid.uuid4()))
        run = next((item for item in reversed(runs) if item["id"] == run_id), None)
        if run is None:
            run = {
                "id": run_id,
                "agent_id": key,
                "input": payload.input or "",
                "version_id": payload.version_id,
                "status": payload.status or "running",
                "thread_id": None,
                "interrupted": False,
                "error": None,
                "started_at": _now_iso(),
                "updated_at": _now_iso(),
                "events": [],
            }
            runs.append(run)
            if len(runs) > _MAX_SELFTEST_RUNS:
                del runs[: len(runs) - _MAX_SELFTEST_RUNS]
        if payload.input is not None:
            run["input"] = payload.input
        if payload.version_id is not None:
            run["version_id"] = payload.version_id
        if payload.status is not None:
            run["status"] = payload.status
        if payload.thread_id is not None:
            run["thread_id"] = payload.thread_id
        if payload.interrupted is not None:
            run["interrupted"] = bool(payload.interrupted)
        if payload.error is not None:
            run["error"] = payload.error
        if payload.events:
            run["events"].extend(item.model_dump() for item in payload.events)
            if len(run["events"]) > _MAX_SELFTEST_EVENTS:
                del run["events"][: len(run["events"]) - _MAX_SELFTEST_EVENTS]
        run["updated_at"] = _now_iso()
        return {"ok": True, "run_id": run["id"], "events": len(run["events"])}


@router.get("/agents/{agent_id}/debug/selftest/latest")
async def latest_selftest(agent_id: uuid.UUID) -> dict[str, Any]:
    async with _SELFTEST_LOCK:
        runs = _SELFTEST_RUNS.get(str(agent_id)) or []
        run = runs[-1] if runs else None
        return {"run": run}


@router.post("/agents/{agent_id}/debug/runs/stream")
async def debug_run_stream(
    agent_id: uuid.UUID, payload: DebugRunRequest, session: Session
) -> StreamingResponse:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    if not payload.input:
        raise AppError("VALIDATION_ERROR", "input is required", status_code=400)

    version = await _resolve_version(session, agent_id, payload.version_id)
    runtime = await start_runtime(session, version, "draft")

    if payload.thread_id:
        thread_id = payload.thread_id
    else:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(f"{runtime.base_url}/threads", json={})
        if resp.status_code >= 400:
            raise AppError(
                "RUNTIME_UNAVAILABLE",
                f"aegra rejected thread: {resp.status_code} {resp.text[:300]}",
                status_code=502,
            )
        thread_id = resp.json().get("thread_id")
        if not thread_id:
            raise AppError("RUNTIME_UNAVAILABLE", "aegra returned no thread_id", status_code=502)

    body = {
        "assistant_id": get_settings().aegra_graph_id,
        "stream_mode": STREAM_MODES,
        "input": payload.input,
    }
    return StreamingResponse(
        _debug_stream(runtime.base_url, str(thread_id), body, str(version.id)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/agents/{agent_id}/debug/threads/{thread_id}/resume/stream")
async def debug_resume_stream(
    agent_id: uuid.UUID,
    thread_id: str,
    payload: DebugResumeRequest,
    session: Session,
) -> StreamingResponse:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)

    version = await _resolve_version(session, agent_id, payload.version_id)
    runtime = await start_runtime(session, version, "draft")
    body = {
        "assistant_id": get_settings().aegra_graph_id,
        "stream_mode": STREAM_MODES,
        "command": {"resume": payload.resume},
    }
    return StreamingResponse(
        _debug_stream(runtime.base_url, thread_id, body, str(version.id)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
