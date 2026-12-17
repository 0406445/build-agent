"""设计契约读写（CONTRACTS §2.2.2）。"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent, Draft
from app.schemas.design import DesignOut, DesignPayload
from app.services.design_review import review_design

router = APIRouter(tags=["design"])

Session = Annotated[AsyncSession, Depends(get_session)]


async def _draft(session: AsyncSession, agent_id: uuid.UUID) -> Draft:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    draft = await session.scalar(select(Draft).where(Draft.agent_id == agent_id))
    if draft is None:
        raise AppError("NOT_FOUND", "draft not found", status_code=404)
    return draft


@router.get("/agents/{agent_id}/design", response_model=DesignOut)
async def get_design(agent_id: uuid.UUID, session: Session) -> DesignOut:
    draft = await _draft(session, agent_id)
    design = draft.design or {}
    return DesignOut(**design, issues=review_design(design))


@router.put("/agents/{agent_id}/design", response_model=DesignOut)
async def put_design(
    agent_id: uuid.UUID, payload: DesignPayload, session: Session
) -> DesignOut:
    draft = await _draft(session, agent_id)
    draft.design = payload.model_dump()
    await session.commit()
    return DesignOut(**draft.design, issues=review_design(draft.design))
