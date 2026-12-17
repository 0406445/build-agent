"""发布 / 回滚路由（CONTRACTS §2.5）。"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.pagination import apply_cursor, page_cursor
from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent
from app.models.release import Release
from app.schemas.common import Page
from app.schemas.release import PublishRequest, ReleaseOut, RollbackRequest
from app.services.releases import get_active, publish, rollback

router = APIRouter(tags=["releases"])

Session = Annotated[AsyncSession, Depends(get_session)]


async def _ensure_agent(session: AsyncSession, agent_id: uuid.UUID) -> None:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)


@router.post(
    "/agents/{agent_id}/publish",
    response_model=ReleaseOut,
    status_code=status.HTTP_201_CREATED,
)
async def publish_version(
    agent_id: uuid.UUID, payload: PublishRequest, session: Session
) -> ReleaseOut:
    release = await publish(session, agent_id, payload.agent_version_id, payload.note)
    return ReleaseOut.model_validate(release)


@router.post("/agents/{agent_id}/rollback", response_model=ReleaseOut)
async def rollback_release(
    agent_id: uuid.UUID, payload: RollbackRequest, session: Session
) -> ReleaseOut:
    release = await rollback(session, agent_id, payload.release_id)
    return ReleaseOut.model_validate(release)


@router.get("/agents/{agent_id}/releases", response_model=Page[ReleaseOut])
async def list_releases(
    agent_id: uuid.UUID,
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> Page[ReleaseOut]:
    await _ensure_agent(session, agent_id)
    stmt = (
        select(Release)
        .where(Release.agent_id == agent_id)
        .order_by(Release.published_at.desc(), Release.id.desc())
        .limit(limit + 1)
    )
    stmt = apply_cursor(stmt, Release, cursor, ts_column=Release.published_at)
    rows = list((await session.scalars(stmt)).all())
    return Page(
        items=[ReleaseOut.model_validate(row) for row in rows[:limit]],
        next_cursor=page_cursor(rows, limit, ts_attr="published_at"),
    )


@router.get("/agents/{agent_id}/releases/active", response_model=ReleaseOut)
async def get_active_release(agent_id: uuid.UUID, session: Session) -> ReleaseOut:
    await _ensure_agent(session, agent_id)
    release = await get_active(session, agent_id)
    if release is None:
        raise AppError("NOT_FOUND", "no active release", status_code=404)
    return ReleaseOut.model_validate(release)
