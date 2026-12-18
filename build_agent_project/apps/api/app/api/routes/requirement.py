"""需求摘要路由：持久化。

需求摘要只作为 Builder 对话的上下文参考，不再需要用户确认，也不拦 Build。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent, Draft
from app.schemas.requirement import RequirementInput, RequirementOut

router = APIRouter(tags=["requirement"])

Session = Annotated[AsyncSession, Depends(get_session)]


async def _draft(session: AsyncSession, agent_id: uuid.UUID) -> Draft:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    draft = await session.scalar(select(Draft).where(Draft.agent_id == agent_id))
    if draft is None:
        raise AppError("NOT_FOUND", "draft not found", status_code=404)
    return draft


def _out(draft: Draft) -> RequirementOut:
    data = draft.requirement or {}
    return RequirementOut(
        goal=str(data.get("goal") or ""),
        constraints=list(data.get("constraints") or []),
        open_questions=list(data.get("open_questions") or []),
        assumptions=list(data.get("assumptions") or []),
        acceptance=list(data.get("acceptance") or []),
    )


@router.get("/agents/{agent_id}/requirement", response_model=RequirementOut)
async def get_requirement(agent_id: uuid.UUID, session: Session) -> RequirementOut:
    return _out(await _draft(session, agent_id))


@router.put("/agents/{agent_id}/requirement", response_model=RequirementOut)
async def put_requirement(
    agent_id: uuid.UUID, payload: RequirementInput, session: Session
) -> RequirementOut:
    draft = await _draft(session, agent_id)
    draft.requirement = payload.model_dump()
    draft.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(draft)
    return _out(draft)
