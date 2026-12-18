"""任务板路由：Builder 对话维护「要做 / 在做 / 做完」任务。

任务存在 draft.tasks（JSONB list），与需求卡/设计契约一起按 Agent 草稿保存。
面板只读；写入只通过 GET + PUT 全量替换（Builder 脚本 platform_tasks.mjs 使用）。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent, Draft
from app.schemas.tasks import TaskInput, TaskListInput, TaskListOut, TaskOut

router = APIRouter(tags=["tasks"])

Session = Annotated[AsyncSession, Depends(get_session)]

MAX_TASKS = 100


async def _draft(session: AsyncSession, agent_id: uuid.UUID) -> Draft:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    draft = await session.scalar(select(Draft).where(Draft.agent_id == agent_id))
    if draft is None:
        raise AppError("NOT_FOUND", "draft not found", status_code=404)
    return draft


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _rows(draft: Draft) -> list[dict[str, Any]]:
    raw = draft.tasks or []
    return [dict(item) for item in raw if isinstance(item, dict)]


def _normalize(
    items: list[TaskInput],
    existing: list[dict[str, Any]],
    now: str,
) -> list[dict[str, Any]]:
    if len(items) > MAX_TASKS:
        raise AppError(
            "VALIDATION_ERROR",
            f"too many tasks (max {MAX_TASKS})",
            status_code=400,
        )
    created_by_id = {
        str(row.get("id")): str(row.get("created_at") or now)
        for row in existing
        if row.get("id")
    }
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        task_id = (item.id or "").strip() or uuid.uuid4().hex
        if task_id in seen:
            raise AppError(
                "VALIDATION_ERROR",
                f"duplicate task id: {task_id}",
                status_code=400,
            )
        seen.add(task_id)
        rows.append(
            {
                "id": task_id,
                "title": item.title.strip(),
                "status": item.status,
                "detail": item.detail,
                "source": item.source,
                "created_at": created_by_id.get(task_id, now),
                "updated_at": now,
            }
        )
    return rows


def _out(rows: list[dict[str, Any]]) -> TaskListOut:
    items: list[TaskOut] = []
    for row in rows:
        try:
            items.append(TaskOut(**row))
        except Exception:  # noqa: BLE001, S112 - 跳过历史脏数据，避免整个面板不可用
            continue
    return TaskListOut(items=items)


@router.get("/agents/{agent_id}/tasks", response_model=TaskListOut)
async def get_tasks(agent_id: uuid.UUID, session: Session) -> TaskListOut:
    return _out(_rows(await _draft(session, agent_id)))


@router.put("/agents/{agent_id}/tasks", response_model=TaskListOut)
async def put_tasks(
    agent_id: uuid.UUID, payload: TaskListInput, session: Session
) -> TaskListOut:
    draft = await _draft(session, agent_id)
    rows = _normalize(payload.tasks, _rows(draft), _now_iso())
    draft.tasks = rows
    draft.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(draft)
    return _out(rows)
