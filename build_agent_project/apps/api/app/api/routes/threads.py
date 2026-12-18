"""Thread / Run / SSE 代理（CONTRACTS §2.6 / §6 / §8）。

Control Plane 不自己跑图：只负责选版本、确保 Aegra 容器就绪、建 thread/run、
把 Aegra 的 SSE 归一化成契约事件。

实现要点：用 `POST /threads/{tid}/runs/stream` 一次性「建 run + 订阅」，
避免 run 在 attach 之前就结束导致事件丢失；`metadata` 帧里的 Aegra run_id
拿到后再落 `run_map`，对外仍返回 Control Plane 的 run id。
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import SessionLocal, get_session
from app.models.agent import Agent, AgentVersion
from app.models.release import Release
from app.models.runtime import RunMap, RuntimeInstance, ThreadMap
from app.schemas.common import Page
from app.schemas.threads import (
    ResumeRequest,
    RunOut,
    RunStreamRequest,
    RunTraceResponse,
    ThreadBatchDeleteRequest,
    ThreadBatchDeleteResponse,
    ThreadCreate,
    ThreadDetail,
    ThreadMessagesOut,
    ThreadOut,
)
from app.services.attachments import (
    AttachmentError,
    copy_into_container,
    load_many,
    manifest,
)
from app.services.runtime_manager import start_runtime as _start_runtime

router = APIRouter(tags=["threads"])

Session = Annotated[AsyncSession, Depends(get_session)]
LIMIT = Annotated[int, Query(ge=1, le=100)]

STREAM_MODES = ["messages-tuple", "updates", "tasks", "values", "custom"]


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _active_version(session: AsyncSession, agent_id: uuid.UUID) -> AgentVersion:
    release = await session.scalar(
        select(Release).where(Release.agent_id == agent_id, Release.active.is_(True))
    )
    if release is None:
        raise AppError(
            "CONFLICT",
            "agent has no active release; publish a validated version first",
            status_code=409,
        )
    version = await session.get(AgentVersion, release.agent_version_id)
    if version is None:
        raise AppError("NOT_FOUND", "active release version not found", status_code=404)
    return version


async def _runtime(session: AsyncSession, version: AgentVersion, kind: str) -> RuntimeInstance:
    # start_runtime 会检查容器是否真的在跑；已退出的容器会重建，避免拿到死 base_url
    return await _start_runtime(session, version, kind)


async def _get_thread(session: AsyncSession, thread_id: uuid.UUID) -> ThreadMap:
    thread = await session.get(ThreadMap, thread_id)
    if thread is None:
        raise AppError("NOT_FOUND", f"thread {thread_id} not found", status_code=404)
    return thread


async def _get_run(session: AsyncSession, run_id: uuid.UUID) -> RunMap:
    run = await session.get(RunMap, run_id)
    if run is None:
        raise AppError("NOT_FOUND", f"run {run_id} not found", status_code=404)
    return run


async def _iter_sse(resp: httpx.Response) -> AsyncIterator[tuple[str | None, str]]:
    event: str | None = None
    data_lines: list[str] = []
    async for line in resp.aiter_lines():
        if line == "":
            if data_lines:
                yield event, "\n".join(data_lines)
            event, data_lines = None, []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())


def _map_frame(event: str | None, raw: str) -> list[str]:
    """Aegra 事件名 -> 契约事件名。"""
    if event in {
        "messages/partial",
        "messages/complete",
        "messages/metadata",
        "messages",
        # stream_mode 用 messages-tuple；部分 Aegra 版本按 mode 名发事件名。
        # 实测默认发的是 messages，这里一并兼容，避免降级成 custom 被前端丢弃。
        "messages-tuple",
    }:
        return [sse("messages", _parse(raw))]
    if event == "end":
        return []
    if event == "metadata":
        return []
    if event in {"updates", "tasks", "values", "custom", "error"}:
        return [sse(event, _parse(raw))]
    if event is None:
        return [sse("custom", _parse(raw))]
    return [sse("custom", {"source": event, "data": _parse(raw)})]


def _parse(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _usage_tokens(payload: Any) -> tuple[int, int]:
    """从 messages 帧里累计 usage_metadata。"""
    total_in = total_out = 0
    items = payload if isinstance(payload, list) else [payload]
    for item in items:
        if not isinstance(item, dict):
            continue
        usage = item.get("usage_metadata")
        if not isinstance(usage, dict):
            continue
        total_in += int(usage.get("input_tokens") or 0)
        total_out += int(usage.get("output_tokens") or 0)
    return total_in, total_out


async def _finalize_run(
    run_map_id: uuid.UUID,
    status: str,
    started: float,
    input_tokens: int,
    output_tokens: int,
) -> None:
    settings = get_settings()
    async with SessionLocal() as session:
        run_map = await session.get(RunMap, run_map_id)
        if run_map is None:
            return
        run_map.status = status
        run_map.latency_ms = int((time.monotonic() - started) * 1000)
        if input_tokens or output_tokens:
            run_map.input_tokens = input_tokens
            run_map.output_tokens = output_tokens
            run_map.tokens = input_tokens + output_tokens
            run_map.cost = round(
                (
                    input_tokens * settings.model_input_price_per_mtok
                    + output_tokens * settings.model_output_price_per_mtok
                )
                / 1_000_000,
                6,
            )
        run_map.updated_at = datetime.now(timezone.utc)
        await session.commit()


async def _proxy_stream(
    thread: ThreadMap,
    runtime: RuntimeInstance,
    body: dict[str, Any],
) -> AsyncIterator[str]:
    started = time.monotonic()
    run_map_id: uuid.UUID | None = None
    status = "success"
    interrupted = False
    total_in = total_out = 0
    url = f"{runtime.base_url}/threads/{thread.aegra_thread_id}/runs/stream"
    payload = {
        "assistant_id": get_settings().aegra_graph_id,
        "stream_mode": STREAM_MODES,
        **body,
    }

    try:
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("POST", url, json=payload) as resp:
                if resp.status_code >= 400:
                    detail = (await resp.aread()).decode(errors="replace")
                    status = "error"
                    yield sse(
                        "error",
                        {"code": "RUNTIME_UNAVAILABLE", "message": detail[:400]},
                    )
                    return

                async for event, raw in _iter_sse(resp):
                    if event == "metadata":
                        aegra_run_id = (_parse(raw) or {}).get("run_id") or str(uuid.uuid4())
                        async with SessionLocal() as session:
                            run_map = RunMap(
                                thread_map_id=thread.id,
                                aegra_run_id=aegra_run_id,
                                status="running",
                            )
                            session.add(run_map)
                            await session.commit()
                            await session.refresh(run_map)
                            run_map_id = run_map.id
                        yield sse(
                            "metadata",
                            {"run_id": str(run_map_id), "thread_id": str(thread.id)},
                        )
                        continue

                    if "__interrupt__" in raw:
                        interrupted = True
                    if event and event.startswith("messages"):
                        used_in, used_out = _usage_tokens(_parse(raw))
                        total_in += used_in
                        total_out += used_out
                    for frame in _map_frame(event, raw):
                        yield frame

        if interrupted:
            status = "interrupted"
        yield sse(
            "done",
            {"run_id": str(run_map_id) if run_map_id else None, "status": status},
        )
    except asyncio.CancelledError:
        # 客户端断开：Aegra 会取消 run，这里标记为 cancelled
        status = "cancelled"
        raise
    except httpx.HTTPError as exc:
        status = "error"
        yield sse("error", {"code": "RUNTIME_UNAVAILABLE", "message": str(exc)})
    finally:
        if run_map_id is not None:
            try:
                await asyncio.shield(
                    _finalize_run(run_map_id, status, started, total_in, total_out)
                )
            except asyncio.CancelledError:
                # 外层任务已取消；shield 保证收尾协程继续跑完
                pass


async def _stream_response(
    session: AsyncSession, thread: ThreadMap, body: dict[str, Any]
) -> StreamingResponse:
    version = await session.get(AgentVersion, thread.agent_version_id)
    if version is None:
        raise AppError("NOT_FOUND", "thread version not found", status_code=404)
    runtime = await _runtime(session, version, "prod")
    return StreamingResponse(
        _proxy_stream(thread, runtime, body),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/agents/{agent_id}/threads", response_model=ThreadOut, status_code=201)
async def create_thread(
    agent_id: uuid.UUID, payload: ThreadCreate, session: Session
) -> ThreadOut:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)

    version = await _active_version(session, agent_id)
    runtime = await _runtime(session, version, "prod")

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(f"{runtime.base_url}/threads", json={})
    if resp.status_code >= 400:
        raise AppError(
            "RUNTIME_UNAVAILABLE",
            f"aegra rejected thread: {resp.status_code} {resp.text[:400]}",
            status_code=502,
        )
    aegra_thread_id = resp.json().get("thread_id")
    if not aegra_thread_id:
        raise AppError("RUNTIME_UNAVAILABLE", "aegra returned no thread_id", status_code=502)

    thread = ThreadMap(
        agent_id=agent_id,
        agent_version_id=version.id,
        aegra_thread_id=aegra_thread_id,
        title=payload.title or "",
    )
    session.add(thread)
    await session.commit()
    await session.refresh(thread)
    return ThreadOut.model_validate(thread)


@router.get("/agents/{agent_id}/threads", response_model=Page[ThreadOut])
async def list_threads(agent_id: uuid.UUID, session: Session, limit: LIMIT = 20) -> Page[ThreadOut]:
    rows = list(
        (
            await session.scalars(
                select(ThreadMap)
                .where(ThreadMap.agent_id == agent_id)
                .order_by(ThreadMap.updated_at.desc(), ThreadMap.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    return Page(items=[ThreadOut.model_validate(row) for row in rows], next_cursor=None)


@router.post("/threads/batch-delete", response_model=ThreadBatchDeleteResponse)
async def batch_delete_threads(
    payload: ThreadBatchDeleteRequest, session: Session
) -> ThreadBatchDeleteResponse:
    """批量删除会话及其运行记录（本地记录 + 尽力清理 Aegra 远端会话）。"""
    rows = list(
        (
            await session.scalars(
                select(ThreadMap).where(ThreadMap.id.in_(payload.thread_ids))
            )
        ).all()
    )
    if rows:
        runtime_urls: dict[uuid.UUID, str] = {}
        for thread in rows:
            runtime = await session.scalar(
                select(RuntimeInstance)
                .where(
                    RuntimeInstance.agent_version_id == thread.agent_version_id,
                    RuntimeInstance.kind == "prod",
                    RuntimeInstance.status == "ready",
                )
                .order_by(RuntimeInstance.updated_at.desc())
            )
            if runtime and runtime.base_url:
                runtime_urls[thread.id] = runtime.base_url
        if runtime_urls:
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    for thread in rows:
                        base = runtime_urls.get(thread.id)
                        if not base:
                            continue
                        try:
                            await client.delete(
                                f"{base}/threads/{thread.aegra_thread_id}"
                            )
                        except httpx.HTTPError:
                            continue
            except Exception:
                pass
        for thread in rows:
            await session.delete(thread)
        await session.commit()

    found = {row.id for row in rows}
    return ThreadBatchDeleteResponse(
        deleted=[thread_id for thread_id in payload.thread_ids if thread_id in found],
        skipped=[thread_id for thread_id in payload.thread_ids if thread_id not in found],
    )


@router.get("/threads/{thread_id}", response_model=ThreadDetail)
async def get_thread(thread_id: uuid.UUID, session: Session) -> ThreadDetail:
    thread = await _get_thread(session, thread_id)
    runs = list(
        (
            await session.scalars(
                select(RunMap)
                .where(RunMap.thread_map_id == thread.id)
                .order_by(RunMap.created_at.asc())
            )
        ).all()
    )
    return ThreadDetail(
        thread=ThreadOut.model_validate(thread),
        runs=[RunOut.model_validate(run) for run in runs],
    )


def _extract_thread_title(payload: Any, max_len: int = 60) -> str:
    """从首条用户消息提取会话标题，用于前端会话列表展示。"""
    if not isinstance(payload, dict):
        return ""
    messages = payload.get("messages")
    if not isinstance(messages, list):
        return ""
    for item in messages:
        if not isinstance(item, dict):
            continue
        kind = item.get("role") or item.get("type")
        if kind not in {"user", "human"}:
            continue
        content = item.get("content")
        if isinstance(content, list):
            parts: list[str] = []
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(part["text"])
                elif isinstance(part, str):
                    parts.append(part)
            content = " ".join(parts)
        if not isinstance(content, str):
            continue
        text = " ".join(content.split())
        if text:
            return text[:max_len]
    return ""


@router.get("/threads/{thread_id}/messages", response_model=ThreadMessagesOut)
async def get_thread_messages(
    thread_id: uuid.UUID, session: Session
) -> ThreadMessagesOut:
    """读取 thread 在 Aegra checkpoint 中的完整历史消息。"""
    thread = await _get_thread(session, thread_id)
    version = await session.get(AgentVersion, thread.agent_version_id)
    if version is None:
        raise AppError("NOT_FOUND", "thread version not found", status_code=404)
    runtime = await _runtime(session, version, "prod")

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{runtime.base_url}/threads/{thread.aegra_thread_id}/state"
            )
    except httpx.HTTPError as exc:
        raise AppError(
            "RUNTIME_UNAVAILABLE",
            f"cannot read thread state: {exc}",
            status_code=502,
        ) from exc
    if resp.status_code >= 400:
        raise AppError(
            "RUNTIME_UNAVAILABLE",
            f"cannot read thread state: {resp.status_code} {resp.text[:300]}",
            status_code=502,
        )
    values = resp.json().get("values")
    messages = values.get("messages") if isinstance(values, dict) else None
    if not isinstance(messages, list):
        messages = []
    if not thread.title and messages:
        title = _extract_thread_title({"messages": messages})
        if title:
            thread.title = title
            thread.updated_at = datetime.now(timezone.utc)
            await session.commit()
    return ThreadMessagesOut(messages=messages)


def _with_attachment_notes(payload: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    result = dict(payload)
    note = "\n\n".join(notes)
    messages = result.get("messages")
    if isinstance(messages, list) and messages:
        updated = list(messages)
        last = updated[-1]
        if isinstance(last, dict) and last.get("role") == "user":
            updated[-1] = {**last, "content": f"{last.get('content') or ''}\n\n{note}"}
        else:
            updated.append({"role": "user", "content": note})
        result["messages"] = updated
    else:
        result["messages"] = [{"role": "user", "content": note}]
    return result


async def _runtime_attachment_notes(
    session: AsyncSession, thread: ThreadMap, attachment_ids: list[str]
) -> list[str]:
    if not attachment_ids:
        return []
    version = await session.get(AgentVersion, thread.agent_version_id)
    if version is None:
        raise AppError("NOT_FOUND", "thread version not found", status_code=404)
    try:
        metas = load_many(thread.agent_id, attachment_ids)
        runtime = await _runtime(session, version, "prod")
        await copy_into_container(runtime.container_id or "", thread.agent_id, metas)
    except AttachmentError as exc:
        raise AppError("VALIDATION_ERROR", str(exc), status_code=400) from exc
    return [
        manifest(meta, base=f"/tmp/agent-attachments/{meta['id']}", inline=True)
        for meta in metas
    ]


@router.post("/threads/{thread_id}/runs/stream")
async def stream_run(
    thread_id: uuid.UUID, payload: RunStreamRequest, session: Session
) -> StreamingResponse:
    thread = await _get_thread(session, thread_id)
    body: dict[str, Any] = {}
    if payload.input is not None:
        body["input"] = payload.input
    if payload.attachment_ids:
        if payload.input is None:
            raise AppError("VALIDATION_ERROR", "attachments require input", status_code=400)
        notes = await _runtime_attachment_notes(session, thread, payload.attachment_ids)
        body["input"] = _with_attachment_notes(payload.input, notes)
    if payload.resume is not None:
        body["command"] = {"resume": payload.resume}
    if not body:
        raise AppError("VALIDATION_ERROR", "input or resume is required", status_code=400)
    if not thread.title:
        title = _extract_thread_title(payload.input)
        if title:
            thread.title = title
    thread.updated_at = datetime.now(timezone.utc)
    await session.commit()
    return await _stream_response(session, thread, body)


@router.post("/runs/{run_id}/resume")
async def resume_run(
    run_id: uuid.UUID, payload: ResumeRequest, session: Session
) -> StreamingResponse:
    run = await _get_run(session, run_id)
    thread = await _get_thread(session, run.thread_map_id)
    return await _stream_response(session, thread, {"command": {"resume": payload.resume}})


@router.post("/runs/{run_id}/retry")
async def retry_run(run_id: uuid.UUID, session: Session) -> StreamingResponse:
    """重发该 thread 最后一条 user 消息（复用原 message id，避免历史重复）。"""
    run = await _get_run(session, run_id)
    thread = await _get_thread(session, run.thread_map_id)
    version = await session.get(AgentVersion, thread.agent_version_id)
    if version is None:
        raise AppError("NOT_FOUND", "thread version not found", status_code=404)
    runtime = await _runtime(session, version, "prod")

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{runtime.base_url}/threads/{thread.aegra_thread_id}/state")
    if resp.status_code >= 400:
        raise AppError("RUNTIME_UNAVAILABLE", "cannot read thread state", status_code=502)
    messages = (resp.json().get("values") or {}).get("messages") or []
    last_human = next(
        (m for m in reversed(messages) if isinstance(m, dict) and m.get("type") == "human"),
        None,
    )
    if not last_human:
        raise AppError("VALIDATION_ERROR", "thread has no user message to retry", status_code=400)

    body = {
        "input": {
            "messages": [
                {
                    "role": "user",
                    "content": last_human.get("content") or "",
                    "id": last_human.get("id"),
                }
            ]
        }
    }
    return await _stream_response(session, thread, body)


@router.post("/runs/{run_id}/cancel", response_model=RunOut)
async def cancel_run(run_id: uuid.UUID, session: Session) -> RunOut:
    run = await _get_run(session, run_id)
    thread = await _get_thread(session, run.thread_map_id)
    version = await session.get(AgentVersion, thread.agent_version_id)
    if version is None:
        raise AppError("NOT_FOUND", "thread version not found", status_code=404)
    runtime = await _runtime(session, version, "prod")

    async with httpx.AsyncClient(timeout=30) as client:
        await client.post(
            f"{runtime.base_url}/threads/{thread.aegra_thread_id}/runs/{run.aegra_run_id}/cancel"
        )
    run.status = "cancelled"
    run.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(run)
    return RunOut.model_validate(run)


@router.get("/runs", response_model=Page[RunOut])
async def list_runs(
    session: Session,
    agent_id: uuid.UUID | None = None,
    thread_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: LIMIT = 20,
) -> Page[RunOut]:
    stmt = select(RunMap)
    if thread_id is not None:
        stmt = stmt.where(RunMap.thread_map_id == thread_id)
    if agent_id is not None:
        stmt = stmt.join(ThreadMap, ThreadMap.id == RunMap.thread_map_id).where(
            ThreadMap.agent_id == agent_id
        )
    if status:
        stmt = stmt.where(RunMap.status == status)
    rows = list(
        (await session.scalars(stmt.order_by(RunMap.created_at.desc()).limit(limit))).all()
    )
    return Page(items=[RunOut.model_validate(row) for row in rows], next_cursor=None)


@router.get("/runs/{run_id}", response_model=RunOut)
async def get_run(run_id: uuid.UUID, session: Session) -> RunOut:
    run = await _get_run(session, run_id)
    return RunOut.model_validate(run)


@router.get("/runs/{run_id}/trace", response_model=RunTraceResponse)
async def get_trace(run_id: uuid.UUID, session: Session) -> RunTraceResponse:
    run = await _get_run(session, run_id)
    settings = get_settings()
    trace_id = run.trace_id or run.aegra_run_id
    base = settings.langfuse_base_url.rstrip("/")
    url = f"{base}/trace/{trace_id}" if base and trace_id else None
    return RunTraceResponse(run_id=run.id, trace_id=trace_id, langfuse_url=url)
