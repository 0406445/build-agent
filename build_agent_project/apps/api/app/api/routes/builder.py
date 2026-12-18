"""Builder Chat 路由：会话、消息 SSE、workspace diff/文件。"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, select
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



def _extract_progress(text: str, files: list[dict[str, Any]]) -> dict[str, Any]:
    """从 Builder 回复里解析「交付摘要」（兼容旧「施工日志」）；缺失时按本轮改动兜底。"""
    # 取最后一个出现的标记，避免正文里提前提到「施工日志」时截错段落
    start = max(text.rfind(marker) for marker in ("交付摘要", "施工日志"))
    block = text[start:] if start >= 0 else text[-1200:]

    def field(label: str) -> str | None:
        match = re.search(rf"{label}\s*[：:]\s*([^\n]+)", block)
        return match.group(1).strip() if match else None

    phase = field("阶段")
    last = field("上次交接")
    nxt = field("下一步")
    if not (phase or last or nxt):
        phase = "implement" if files else "chat"
        last = f"修改了 {len(files)} 个文件" if files else "本轮没有代码改动"
        nxt = "明确下一步动作或进入验证"
        source = "derived"
    else:
        source = "builder"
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
                .order_by(BuilderMessage.created_at.asc())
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
    return SessionDetail(
        session=SessionOut.model_validate(row),
        messages=await _message_outs(session, draft, messages),
    )


@router.post(
    "/builder/sessions/{session_id}/messages/{message_id}/branch",
    response_model=SessionDetail,
    status_code=201,
)
async def branch_session_from_message(
    session_id: uuid.UUID, message_id: uuid.UUID, session: Session
) -> SessionDetail:
    """从某条消息创建新对话：复制截至该消息的历史，开启全新 OpenCode 会话。"""
    row = await _session_row(session, session_id)
    await _draft(session, row.agent_id)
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
    sliced = messages[: target_index + 1]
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

    title_text = " ".join((content or display_content).split())[:60]
    if title_text and (
        not row.title.strip()
        or re.fullmatch(
            r"Builder(?:\s+Chat|\s+\d{2}-\d{2}\s+\d{2}:\d{2})", row.title.strip()
        )
    ):
        row.title = title_text
    user_message_id = uuid.uuid4()
    session.add(
        BuilderMessage(
            id=user_message_id,
            session_id=row.id,
            role="user",
            content=display_content,
        )
    )
    await session.commit()

    async def generate() -> AsyncIterator[str]:
        assistant_id = uuid.uuid4()
        text_parts: list[str] = []
        tools: list[dict[str, Any]] = []
        external: str | None = row.external_session_id
        cost = 0.0
        tokens = 0
        error: dict[str, Any] | None = None

        yield sse(
            "metadata",
            {
                "message_id": str(assistant_id),
                "user_message_id": str(user_message_id),
                "session_id": str(row.id),
            },
        )
        # 先把上一轮遗留的未提交改动存成 checkpoint，这样本轮结束后的 commit 只包含本轮改动
        try:
            commit_turn(workspace, f"checkpoint before {row.id}")
        except Exception:  # noqa: BLE001, S110 - git 不可用不应阻断对话
            pass
        try:
            async for event, raw in stream_chat(
                str(workspace), prompt_content, row.external_session_id, request_id=str(row.id)
            ):
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    data = {"raw": raw}
                if event == "text":
                    delta = str(data.get("delta") or "")
                    if delta:
                        text_parts.append(delta)
                    yield sse("text", {"delta": delta})
                elif event == "tool":
                    tools.append(data)
                    yield sse("tool", data)
                elif event == "usage":
                    cost = float(data.get("cost") or cost)
                    tokens = int(data.get("tokens") or tokens)
                    yield sse("usage", {"cost": cost, "tokens": tokens})
                elif event == "self_test":
                    yield sse("self_test", data)
                elif event == "error":
                    error = {
                        "code": str(data.get("code") or "BUILDER_ERROR"),
                        "message": str(data.get("message") or "builder error"),
                    }
                    yield sse("error", error)
                elif event == "done":
                    external = str(data.get("session_id") or external or "") or None
        except AppError as exc:
            error = {"code": exc.code, "message": exc.message}
            yield sse("error", error)

        turn_commit = ""
        try:
            turn_commit = commit_turn(workspace, f"builder turn {assistant_id}")
        except Exception:  # noqa: BLE001 - 提交失败不阻断对话，仅禁用撤回
            turn_commit = ""

        diff = {"patch": "", "files": []}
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

        async with SessionLocal() as db:
            current = await db.get(BuilderSession, row.id)
            if current is not None:
                if external:
                    current.external_session_id = external
                current.progress = _extract_progress("".join(text_parts), diff["files"])
                current.updated_at = datetime.now(UTC)
            db.add(
                BuilderMessage(
                    id=assistant_id,
                    session_id=row.id,
                    role="assistant",
                    content="".join(text_parts),
                    tool_calls={
                        "events": tools,
                        "cost": cost,
                        "tokens": tokens,
                        "error": error,
                    },
                )
            )
            if turn_commit:
                db.add(
                    WorkspaceSnapshot(
                        session_id=row.id,
                        message_id=assistant_id,
                        draft_id=draft.id,
                        git_commit=turn_commit,
                        diff=diff["patch"][:200000],
                    )
                )
            if design is not None:
                current_draft = await db.get(Draft, draft.id)
                if current_draft is not None:
                    current_draft.design = design
            await db.commit()

        yield sse(
            "done",
            {
                "message_id": str(assistant_id),
                "session_id": str(row.id),
                "external_session_id": external,
                "diff": diff,
                "code_changed": bool(turn_commit),
                "error": error,
            },
        )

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
