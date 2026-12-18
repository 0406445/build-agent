"""Builder Chat 路由：会话、消息 SSE、workspace diff/文件。"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import case, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import SessionLocal, get_session
from app.models.agent import Agent, Draft
from app.models.build import WorkspaceSnapshot
from app.models.builder import BuilderMessage, BuilderSession
from app.schemas.builder import (
    ChatRequest,
    DiffResponse,
    FileContent,
    FileEntry,
    MessageOut,
    SessionBatchDeleteRequest,
    SessionBatchDeleteResponse,
    SessionCreate,
    SessionDetail,
    SessionOut,
)
from app.schemas.common import Page
from app.services.attachments import (
    AttachmentError,
    copy_into_workspace,
    load_many,
    manifest,
)
from app.services.builder_client import cancel as cancel_sidecar
from app.services.builder_client import health as sidecar_health
from app.services.builder_client import stream_chat
from app.services.code_source import workspace_dir
from app.services.workspace import (
    commit_turn,
    git_diff,
    list_files,
    read_file,
    revert_turn,
)

router = APIRouter(tags=["builder"])

Session = Annotated[AsyncSession, Depends(get_session)]


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


FLUSH_INTERVAL_S = 0.4


@dataclass
class ActiveBuilderRun:
    """进行中的 Builder 轮次：与 HTTP 连接解耦，刷新页面后可重新订阅。"""

    session_id: str
    assistant_id: str
    user_message_id: str
    text_parts: list[str] = field(default_factory=list)
    tools: list[dict[str, Any]] = field(default_factory=list)
    cost: float = 0.0
    tokens: int = 0
    error: dict[str, Any] | None = None
    done: bool = False
    last_flush: float = field(default_factory=time.monotonic)
    subscribers: set[asyncio.Queue[tuple[str, Any]]] = field(default_factory=set)
    task: asyncio.Task[None] | None = None

    def content(self) -> str:
        return "".join(self.text_parts)

    def payload(self) -> dict[str, Any]:
        return {
            "events": self.tools,
            "cost": self.cost,
            "tokens": self.tokens,
            "error": self.error,
        }

    def publish(self, event: str, data: Any) -> None:
        for queue in list(self.subscribers):
            queue.put_nowait((event, data))

    def subscribe(self) -> asyncio.Queue[tuple[str, Any]]:
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[tuple[str, Any]]) -> None:
        self.subscribers.discard(queue)


# key: session_id（字符串）
_ACTIVE_RUNS: dict[str, ActiveBuilderRun] = {}


async def _flush_run(run: ActiveBuilderRun, *, finished: bool = False) -> None:
    """把当前已生成的内容增量写库，保证刷新/断线后历史里能看到进度。"""
    run.last_flush = time.monotonic()
    async with SessionLocal() as db:
        message = await db.get(BuilderMessage, uuid.UUID(run.assistant_id))
        if message is None:
            return
        message.content = run.content()
        message.tool_calls = run.payload()
        if finished:
            message.created_at = datetime.now(UTC)
        await db.commit()


async def _maybe_flush(run: ActiveBuilderRun, force: bool = False) -> None:
    if not force and time.monotonic() - run.last_flush < FLUSH_INTERVAL_S:
        return
    try:
        await _flush_run(run)
    except Exception:  # noqa: BLE001 - 增量落库失败不应中断对话
        pass


async def _run_builder_turn(
    run: ActiveBuilderRun,
    workspace: Path,
    prompt_content: str,
    external_session_id: str | None,
    draft_id: uuid.UUID,
) -> None:
    """后台执行一轮 Builder：消费 sidecar 事件流、增量落库、广播给订阅者。"""
    external = external_session_id
    try:
        try:
            async for event, raw in stream_chat(
                str(workspace),
                prompt_content,
                external_session_id,
                request_id=run.session_id,
            ):
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    data = {"raw": raw}
                if event == "text":
                    delta = str(data.get("delta") or "")
                    if delta:
                        run.text_parts.append(delta)
                    run.publish("text", {"delta": delta})
                    await _maybe_flush(run)
                elif event == "tool":
                    run.tools.append(data)
                    run.publish("tool", data)
                    await _maybe_flush(run, force=True)
                elif event == "usage":
                    run.cost = float(data.get("cost") or run.cost)
                    run.tokens = int(data.get("tokens") or run.tokens)
                    run.publish("usage", {"cost": run.cost, "tokens": run.tokens})
                elif event == "self_test":
                    run.publish("self_test", data)
                elif event == "error":
                    run.error = {
                        "code": str(data.get("code") or "BUILDER_ERROR"),
                        "message": str(data.get("message") or "builder error"),
                    }
                    run.publish("error", run.error)
                elif event == "done":
                    external = str(data.get("session_id") or external or "") or None
        except AppError as exc:
            run.error = {"code": exc.code, "message": exc.message}
            run.publish("error", run.error)
        except asyncio.CancelledError:
            run.error = {"code": "INTERRUPTED", "message": "Builder 运行被中断"}
            raise
        except Exception as exc:  # noqa: BLE001
            run.error = {"code": "BUILDER_ERROR", "message": str(exc) or "builder error"}
            run.publish("error", run.error)

        turn_commit = ""
        try:
            turn_commit = commit_turn(workspace, f"builder turn {run.assistant_id}")
        except Exception:  # noqa: BLE001 - 提交失败不阻断对话，仅禁用撤回
            turn_commit = ""

        diff: dict[str, Any] = {"patch": "", "files": []}
        try:
            diff = git_diff(workspace)
        except AppError:
            pass

        design: dict[str, Any] | None = None
        design_path = workspace / "design.json"
        if design_path.is_file():
            try:
                design = json.loads(design_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                design = None

        completed_at = datetime.now(UTC)
        try:
            async with SessionLocal() as db:
                current = await db.get(BuilderSession, uuid.UUID(run.session_id))
                # 会话可能在运行期间被删除：此时跳过落库，避免外键错误
                if current is not None:
                    if external:
                        current.external_session_id = external
                    current.progress = _extract_progress(run.content(), diff["files"])
                    current.updated_at = completed_at
                    message = await db.get(BuilderMessage, uuid.UUID(run.assistant_id))
                    if message is None:
                        message = BuilderMessage(
                            id=uuid.UUID(run.assistant_id),
                            session_id=uuid.UUID(run.session_id),
                            role="assistant",
                        )
                        db.add(message)
                    message.content = run.content()
                    message.tool_calls = run.payload()
                    # 占位消息和用户消息是同一事务插入的，created_at 相同；
                    # 完成时改为实际回复时间，避免用户与 Builder 显示同一时间戳。
                    message.created_at = completed_at
                    if turn_commit:
                        db.add(
                            WorkspaceSnapshot(
                                session_id=uuid.UUID(run.session_id),
                                message_id=uuid.UUID(run.assistant_id),
                                draft_id=draft_id,
                                git_commit=turn_commit,
                                diff=diff["patch"][:200000],
                            )
                        )
                    if design is not None:
                        current_draft = await db.get(Draft, draft_id)
                        if current_draft is not None:
                            current_draft.design = design
                    await db.commit()
        except Exception as exc:  # noqa: BLE001 - 落库失败也要通知订阅者结束
            if run.error is None:
                run.error = {
                    "code": "BUILDER_ERROR",
                    "message": str(exc) or "builder finalize error",
                }

        run.publish(
            "done",
            {
                "message_id": run.assistant_id,
                "session_id": run.session_id,
                "external_session_id": external,
                "diff": diff,
                "code_changed": bool(turn_commit),
                "error": run.error,
                "completed_at": completed_at.isoformat(),
            },
        )
    except asyncio.CancelledError:
        run.error = run.error or {
            "code": "INTERRUPTED",
            "message": "Builder 运行被中断",
        }
        completed_at = datetime.now(UTC)
        try:
            await asyncio.shield(_flush_run(run, finished=True))
        except Exception:  # noqa: BLE001
            pass
        run.publish("error", run.error)
        run.publish(
            "done",
            {
                "message_id": run.assistant_id,
                "session_id": run.session_id,
                "external_session_id": external_session_id,
                "diff": {"patch": "", "files": []},
                "code_changed": False,
                "error": run.error,
                "completed_at": completed_at.isoformat(),
            },
        )
        raise
    finally:
        run.done = True
        _ACTIVE_RUNS.pop(run.session_id, None)



def _extract_progress(text: str, files: list[dict[str, Any]]) -> dict[str, Any]:
    """从 Builder 回复里解析「本轮总结」（兼容旧「交付摘要」「施工日志」）；缺失时按本轮改动兜底。"""
    # 取最后一个出现的标记，避免正文里提前提到「总结」时截错段落
    start = max(text.rfind(marker) for marker in ("本轮总结", "交付摘要", "施工日志"))
    block = text[start:] if start >= 0 else text[-1200:]

    def field(*labels: str) -> str | None:
        for label in labels:
            match = re.search(rf"{label}\s*[：:]\s*([^\n]+)", block)
            if match and match.group(1).strip():
                return match.group(1).strip()
        return None

    phase = field("阶段")
    change = field("改了什么", "变更")
    last = field("上次交接")
    nxt = field("下一步")
    if not (phase or last or nxt or change):
        phase = "implement" if files else "chat"
        last = f"修改了 {len(files)} 个文件" if files else "本轮没有代码改动"
        nxt = "明确下一步动作或进入验证"
        source = "derived"
    else:
        source = "builder"
        phase = phase or ("implement" if files else "chat")
        last = change or last or ""
    return {
        "phase": phase or "unknown",
        "last_handoff": last or "",
        "next": nxt or "",
        "updated_at": datetime.now(UTC).isoformat(),
        "source": source,
    }


async def _draft(session: AsyncSession, agent_id: uuid.UUID) -> Draft:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    draft = await session.scalar(select(Draft).where(Draft.agent_id == agent_id))
    if draft is None:
        raise AppError("NOT_FOUND", "draft not found", status_code=404)
    return draft


async def _session_row(session: AsyncSession, session_id: uuid.UUID) -> BuilderSession:
    row = await session.get(BuilderSession, session_id)
    if row is None:
        raise AppError("NOT_FOUND", f"builder session {session_id} not found", status_code=404)
    return row


@router.post("/agents/{agent_id}/builder/sessions", response_model=SessionOut, status_code=201)
async def create_session(
    agent_id: uuid.UUID, payload: SessionCreate, session: Session
) -> SessionOut:
    await _draft(session, agent_id)
    title = (payload.title or "").strip() or f"Builder {datetime.now():%m-%d %H:%M}"
    row = BuilderSession(agent_id=agent_id, title=title, status="active")
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return SessionOut.model_validate(row)


@router.get("/agents/{agent_id}/builder/sessions", response_model=Page[SessionOut])
async def list_sessions(
    agent_id: uuid.UUID, session: Session, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> Page[SessionOut]:
    rows = list(
        (
            await session.scalars(
                select(BuilderSession)
                .where(BuilderSession.agent_id == agent_id)
                .order_by(BuilderSession.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    return Page(items=[SessionOut.model_validate(row) for row in rows], next_cursor=None)


@router.post("/builder/sessions/batch-delete", response_model=SessionBatchDeleteResponse)
async def batch_delete_sessions(
    payload: SessionBatchDeleteRequest, session: Session
) -> SessionBatchDeleteResponse:
    """批量删除 Builder 会话及其消息记录。"""
    rows = list(
        (
            await session.scalars(
                select(BuilderSession).where(BuilderSession.id.in_(payload.session_ids))
            )
        ).all()
    )
    if rows:
        ids = [row.id for row in rows]
        await session.execute(
            delete(BuilderMessage).where(BuilderMessage.session_id.in_(ids))
        )
        await session.execute(
            delete(WorkspaceSnapshot).where(WorkspaceSnapshot.session_id.in_(ids))
        )
        for row in rows:
            await session.delete(row)
        await session.commit()

    found = {row.id for row in rows}
    return SessionBatchDeleteResponse(
        deleted=[session_id for session_id in payload.session_ids if session_id in found],
        skipped=[session_id for session_id in payload.session_ids if session_id not in found],
    )


async def _ordered_messages(
    session: AsyncSession, session_id: uuid.UUID
) -> list[BuilderMessage]:
    return list(
        (
            await session.scalars(
                select(BuilderMessage)
                .where(BuilderMessage.session_id == session_id)
                .order_by(
                    BuilderMessage.created_at.asc(),
                    # 同一轮 user / assistant 可能在同一时间戳落库，保证 user 在前
                    case((BuilderMessage.role == "user", 0), else_=1),
                )
            )
        ).all()
    )


async def _message_outs(
    session: AsyncSession,
    draft: Draft,
    messages: list[BuilderMessage],
) -> list[MessageOut]:
    ids = [message.id for message in messages]
    changed: set[uuid.UUID] = set()
    if ids:
        rows = (
            await session.scalars(
                select(WorkspaceSnapshot.message_id).where(
                    WorkspaceSnapshot.draft_id == draft.id,
                    WorkspaceSnapshot.message_id.in_(ids),
                )
            )
        ).all()
        changed = {row for row in rows if row is not None}
    return [
        MessageOut.model_validate(message).model_copy(
            update={"code_changed": message.id in changed}
        )
        for message in messages
    ]


def _format_history(messages: list[BuilderMessage], max_chars: int = 12000) -> str:
    """把分支会话里复制过来的历史对话拼成上下文，供新 OpenCode 会话继续。"""
    parts: list[str] = []
    for message in messages:
        if message.role not in {"user", "assistant"}:
            continue
        text = (message.content or "").strip()
        if not text:
            continue
        if len(text) > 2000:
            text = text[:2000] + "…"
        parts.append(("用户" if message.role == "user" else "Builder") + "：" + text)
    if not parts:
        return ""
    joined = "\n\n".join(parts)
    return joined[-max_chars:]


@router.get("/builder/sessions/{session_id}", response_model=SessionDetail)
async def get_session_detail(session_id: uuid.UUID, session: Session) -> SessionDetail:
    row = await _session_row(session, session_id)
    draft = await _draft(session, row.agent_id)
    messages = await _ordered_messages(session, row.id)
    outs = await _message_outs(session, draft, messages)
    run = _ACTIVE_RUNS.get(str(row.id))
    if run is not None:
        # 运行中的轮次直接返回内存里的最新内容，并标记 streaming 供前端续接
        for index, out in enumerate(outs):
            if str(out.id) == run.assistant_id:
                outs[index] = out.model_copy(
                    update={
                        "content": run.content(),
                        "tool_calls": run.payload(),
                        "streaming": True,
                    }
                )
                break
    return SessionDetail(
        session=SessionOut.model_validate(row),
        messages=outs,
    )


@router.post(
    "/builder/sessions/{session_id}/messages/{message_id}/branch",
    response_model=SessionDetail,
    status_code=201,
)
async def branch_session_from_message(
    session_id: uuid.UUID, message_id: uuid.UUID, session: Session
) -> SessionDetail:
    """从某条消息创建新对话：复制截至该消息的历史并恢复对应代码状态。"""
    row = await _session_row(session, session_id)
    draft = await _draft(session, row.agent_id)
    messages = await _ordered_messages(session, row.id)
    target_index = next(
        (index for index, message in enumerate(messages) if message.id == message_id),
        None,
    )
    if target_index is None:
        raise AppError("NOT_FOUND", f"message {message_id} not found", status_code=404)
    target = messages[target_index]
    if target.role not in {"user", "assistant"}:
        raise AppError(
            "VALIDATION_ERROR", "只能从用户或 Builder 消息创建新对话", status_code=400
        )
    if str(row.id) in _ACTIVE_RUNS:
        raise AppError(
            "CONFLICT",
            "session is still running; wait for it to finish or cancel it",
            status_code=409,
        )
    # 从用户消息分支时，把这条用户消息撤回输入框，不复制进新会话历史，
    # 避免新会话里出现重复的用户消息；从 Builder 回复分支则保留到该回复为止。
    # 分支只复制对话，不改动工作区代码。
    sliced = messages[:target_index] if target.role == "user" else messages[: target_index + 1]

    base_title = row.title.strip() or "Builder 会话"
    new_session = BuilderSession(
        agent_id=row.agent_id,
        title=f"{base_title[:48]} · 分支",
        status="active",
        external_session_id=None,
        progress=row.progress,
    )
    session.add(new_session)
    await session.flush()
    for message in sliced:
        session.add(
            BuilderMessage(
                session_id=new_session.id,
                role=message.role,
                content=message.content,
                tool_calls=message.tool_calls,
                created_at=message.created_at,
            )
        )
    await session.commit()
    await session.refresh(new_session)
    copied = await _ordered_messages(session, new_session.id)
    return SessionDetail(
        session=SessionOut.model_validate(new_session),
        messages=[MessageOut.model_validate(message) for message in copied],
    )


@router.post("/builder/sessions/{session_id}/messages/stream")
async def stream_message(
    session_id: uuid.UUID, payload: ChatRequest, session: Session
) -> StreamingResponse:
    row = await _session_row(session, session_id)
    draft = await _draft(session, row.agent_id)
    workspace = workspace_dir(draft)
    # .git 是 diff 初始化时可能自动建的，不算代码
    has_code = workspace.is_dir() and any(
        child.name not in {".git", ".venv", "node_modules"} for child in workspace.iterdir()
    )
    if not has_code:
        raise AppError(
            "CONFLICT",
            "workspace is empty; upload code before using Builder Chat",
            status_code=409,
        )

    await sidecar_health()

    content = payload.content.strip()
    display_content = content
    prompt_content = content
    if payload.attachment_ids:
        try:
            metas = load_many(row.agent_id, payload.attachment_ids)
            copy_into_workspace(row.agent_id, metas, workspace)
            notes = [
                manifest(meta, base=f".attachments/{meta['id']}", inline=True)
                for meta in metas
            ]
            names = ", ".join(
                item["path"] for meta in metas for item in meta.get("files", [])
            )
            display_content = f"{content}\n\n[附件] {names}"
            prompt_content = f"{content}\n\n" + "\n\n".join(notes)
        except AttachmentError as exc:
            raise AppError("VALIDATION_ERROR", str(exc), status_code=400) from exc

    # 分支出来的新会话没有 external_session_id，但带有复制过来的历史消息：
    # 首轮把它拼进 prompt，让新的 OpenCode 会话知道之前聊过什么。
    if not row.external_session_id:
        prior = await _ordered_messages(session, row.id)
        history_text = _format_history(prior)
        if history_text:
            prompt_content = (
                "[历史对话（本会话从某条消息分支创建，以下是之前的对话内容）]\n"
                f"{history_text}\n\n[当前消息]\n{prompt_content}"
            )

    if str(row.id) in _ACTIVE_RUNS:
        raise AppError(
            "CONFLICT",
            "session is still running; wait for it to finish or cancel it",
            status_code=409,
        )

    title_text = " ".join((content or display_content).split())[:60]
    if title_text and (
        not row.title.strip()
        or re.fullmatch(
            r"Builder(?:\s+Chat|\s+\d{2}-\d{2}\s+\d{2}:\d{2})", row.title.strip()
        )
    ):
        row.title = title_text
    user_message_id = uuid.uuid4()
    assistant_id = uuid.uuid4()
    session.add(
        BuilderMessage(
            id=user_message_id,
            session_id=row.id,
            role="user",
            content=display_content,
        )
    )
    # 先把 assistant 占位消息落库，后续增量更新，刷新页面也能看到正在生成的内容
    session.add(
        BuilderMessage(
            id=assistant_id,
            session_id=row.id,
            role="assistant",
            content="",
            tool_calls={"events": [], "cost": 0, "tokens": 0, "error": None},
        )
    )
    await session.commit()

    run = ActiveBuilderRun(
        session_id=str(row.id),
        assistant_id=str(assistant_id),
        user_message_id=str(user_message_id),
    )
    # 先订阅再启动任务，避免漏掉最开始的事件
    queue = run.subscribe()
    _ACTIVE_RUNS[run.session_id] = run

    async def consume() -> None:
        # 先把上一轮遗留的未提交改动存成 checkpoint，这样本轮结束后的 commit 只包含本轮改动
        try:
            commit_turn(workspace, f"checkpoint before {row.id}")
        except Exception:  # noqa: BLE001, S110 - git 不可用不应阻断对话
            pass
        await _run_builder_turn(
            run, workspace, prompt_content, row.external_session_id, draft.id
        )

    run.task = asyncio.create_task(consume())

    async def generate() -> AsyncIterator[str]:
        try:
            yield sse(
                "metadata",
                {
                    "message_id": run.assistant_id,
                    "user_message_id": run.user_message_id,
                    "session_id": run.session_id,
                },
            )
            while True:
                event, data = await queue.get()
                yield sse(event, data)
                if event == "done":
                    break
        finally:
            # 客户端断开（刷新/关闭页面）只取消订阅，后台任务继续跑并落库
            run.unsubscribe(queue)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/builder/sessions/{session_id}/stream")
async def reattach_stream(session_id: uuid.UUID) -> StreamingResponse:
    """刷新后重新接入当前会话进行中的 Builder 流：先发全量快照，再续传增量事件。"""
    run = _ACTIVE_RUNS.get(str(session_id))
    if run is None or run.done:
        raise AppError(
            "NOT_FOUND",
            "no active builder run for this session",
            status_code=404,
        )
    queue = run.subscribe()
    snapshot = {
        "message_id": run.assistant_id,
        "user_message_id": run.user_message_id,
        "session_id": run.session_id,
        "content": run.content(),
        "tools": list(run.tools),
        "cost": run.cost,
        "tokens": run.tokens,
        "error": run.error,
    }

    async def generate() -> AsyncIterator[str]:
        try:
            yield sse("snapshot", snapshot)
            while True:
                event, data = await queue.get()
                yield sse(event, data)
                if event == "done":
                    break
        finally:
            run.unsubscribe(queue)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/builder/sessions/{session_id}/cancel")
async def cancel_session(session_id: uuid.UUID, session: Session) -> dict[str, bool]:
    await _session_row(session, session_id)
    return {"cancelled": await cancel_sidecar(str(session_id))}


@router.post(
    "/builder/sessions/{session_id}/messages/{message_id}/revert-code",
    response_model=DiffResponse,
)
async def revert_message_code(
    session_id: uuid.UUID, message_id: uuid.UUID, session: Session
) -> DiffResponse:
    """撤回某条 Builder 消息产生的代码改动（工作区 git 提交）。"""
    row = await _session_row(session, session_id)
    draft = await _draft(session, row.agent_id)
    message = await session.get(BuilderMessage, message_id)
    if message is None or message.session_id != row.id:
        raise AppError("NOT_FOUND", f"message {message_id} not found", status_code=404)
    snapshot = await session.scalar(
        select(WorkspaceSnapshot).where(
            WorkspaceSnapshot.draft_id == draft.id,
            WorkspaceSnapshot.message_id == message_id,
        )
    )
    if snapshot is None or not snapshot.git_commit:
        raise AppError(
            "VALIDATION_ERROR", "这条消息没有可撤回的代码改动", status_code=400
        )
    workspace = workspace_dir(draft)
    revert_turn(workspace, snapshot.git_commit)
    await session.delete(snapshot)
    design_path = workspace / "design.json"
    if design_path.is_file():
        try:
            design = json.loads(design_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            design = None
        if design is not None:
            draft.design = design
    await session.commit()
    try:
        diff = git_diff(workspace)
    except AppError as exc:
        raise AppError(exc.code, exc.message, status_code=exc.status_code) from exc
    return DiffResponse(**diff)


@router.get("/agents/{agent_id}/draft/diff", response_model=DiffResponse)
async def draft_diff(agent_id: uuid.UUID, session: Session) -> DiffResponse:
    draft = await _draft(session, agent_id)
    diff = git_diff(workspace_dir(draft))
    return DiffResponse(**diff)


@router.get("/agents/{agent_id}/draft/files", response_model=list[FileEntry])
async def draft_files(agent_id: uuid.UUID, session: Session) -> list[FileEntry]:
    draft = await _draft(session, agent_id)
    return [FileEntry(**item) for item in list_files(workspace_dir(draft))]


@router.get("/agents/{agent_id}/draft/file", response_model=FileContent)
async def draft_file(
    agent_id: uuid.UUID, session: Session, path: str = Query(min_length=1)
) -> FileContent:
    draft = await _draft(session, agent_id)
    return FileContent(**read_file(workspace_dir(draft), path))
