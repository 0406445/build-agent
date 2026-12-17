"""需求确认路由：持久化 + Build 门禁。"""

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
        confirmed_at=draft.requirement_confirmed_at,
    )


@router.get("/agents/{agent_id}/requirement", response_model=RequirementOut)
async def get_requirement(agent_id: uuid.UUID, session: Session) -> RequirementOut:
    return _out(await _draft(session, agent_id))


@router.put("/agents/{agent_id}/requirement", response_model=RequirementOut)
async def put_requirement(
    agent_id: uuid.UUID, payload: RequirementInput, session: Session
) -> RequirementOut:
    draft = await _draft(session, agent_id)
    changed = payload.model_dump()
    previous = draft.requirement or {}
    if previous.get("goal") != changed.get("goal") or previous.get(
        "acceptance"
    ) != changed.get("acceptance"):
        # 目标/验收标准变了，需要重新确认
        draft.requirement_confirmed_at = None
    draft.requirement = changed
    draft.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(draft)
    return _out(draft)


@router.post("/agents/{agent_id}/requirement/confirm", response_model=RequirementOut)
async def confirm_requirement(agent_id: uuid.UUID, session: Session) -> RequirementOut:
    draft = await _draft(session, agent_id)
    requirement = draft.requirement or {}
    unresolved = [
        q for q in requirement.get("open_questions", []) if not q.get("resolved", False)
    ]
    if unresolved:
        raise AppError(
            "VALIDATION_ERROR",
            f"{len(unresolved)} open question(s) must be resolved before confirmation",
            status_code=400,
            details={"open_questions": unresolved},
        )
    if not requirement.get("goal"):
        raise AppError("VALIDATION_ERROR", "goal is required before confirmation", status_code=400)
    draft.requirement_confirmed_at = datetime.now(timezone.utc)
    draft.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(draft)
    return _out(draft)
