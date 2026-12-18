"""任务板路由：Builder 对话维护「要做 / 在做 / 做完」任务。

任务存在 draft.tasks（JSONB list），与需求卡/设计契约一起按 Agent 草稿保存。
面板只读；写入只通过 GET + PUT 全量替换（Builder 脚本 platform_tasks.mjs 使用）。

规则：
- 活跃 todo 最多 10 条（满了拒绝新增，要求先完成/归档/转 blocked）；
- 活跃 done 只保留最近 5 条，更早的自动归档（archived_at）；
- 归档任务不进入 Builder 每轮注入，只作为历史记录供 UI 折叠查看。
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
MAX_ACTIVE_TODO = 10
MAX_ACTIVE_DONE = 5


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
    existing_by_id = {
        str(row.get("id")): row for row in existing if row.get("id")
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
        previous = existing_by_id.get(task_id) or {}
        was_archived = bool(previous.get("archived_at"))
        archived_at_raw = previous.get("archived_at")
        archived = bool(item.archived) or was_archived
        if archived:
            archived_at = str(archived_at_raw) if archived_at_raw else now
        else:
            archived_at = None
        unchanged = bool(
            previous
            and str(previous.get("title") or "") == item.title
            and str(previous.get("status") or "") == item.status
            and str(previous.get("detail") or "") == item.detail
            and str(previous.get("source") or "builder") == item.source
            and was_archived == archived
        )
        updated_at = (
            str(previous.get("updated_at") or now) if unchanged else now
        )
        rows.append(
            {
                "id": task_id,
                "title": item.title,
                "status": item.status,
                "detail": item.detail,
                "source": item.source,
                "created_at": str(previous.get("created_at") or now),
                "updated_at": updated_at,
                "archived_at": archived_at,
            }
        )

    active_todo = [
        row for row in rows if not row["archived_at"] and row["status"] == "todo"
    ]
    if len(active_todo) > MAX_ACTIVE_TODO:
        raise AppError(
            "VALIDATION_ERROR",
            f"待做任务最多 {MAX_ACTIVE_TODO} 条（当前 {len(active_todo)} 条）：请先完成、删除或归档旧任务，或把暂不做的标记为 blocked",
            status_code=400,
        )

    # 活跃 done 只保留最近 MAX_ACTIVE_DONE 条，其余自动归档
    active_done = [
        row for row in rows if not row["archived_at"] and row["status"] == "done"
    ]
    if len(active_done) > MAX_ACTIVE_DONE:
        active_done.sort(key=lambda row: row["updated_at"], reverse=True)
        for row in active_done[MAX_ACTIVE_DONE:]:
            row["archived_at"] = now
    return rows


def _out(rows: list[dict[str, Any]]) -> TaskListOut:
    active: list[TaskOut] = []
    archived: list[TaskOut] = []
    for row in rows:
        try:
            task = TaskOut(**row)
        except Exception:  # noqa: BLE001, S112 - 跳过历史脏数据，避免整个面板不可用
            continue
        if task.archived_at is not None:
            archived.append(task)
        else:
            active.append(task)
    return TaskListOut(items=active, archived=archived)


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
