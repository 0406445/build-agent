"""Agent / Version 路由（CONTRACTS §2.1）。"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.pagination import apply_cursor, page_cursor
from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent, AgentVersion, Draft
from app.schemas.agent import AgentCreate, AgentOut, AgentPatch, AgentVersionOut
from app.models.build import Build, GraphSnapshot, WorkspaceSnapshot
from app.models.builder import BuilderMessage, BuilderSession
from app.models.release import Release
from app.models.runtime import RunMap, RuntimeInstance, ThreadMap
from app.models.secret import Secret
from app.models.verification import VerificationCase, VerificationRun
from app.schemas.common import Page
from app.services.agent_cleanup import cleanup_agent_resources
from app.services.agents import create_agent, update_agent

router = APIRouter(tags=["agents"])

Session = Annotated[AsyncSession, Depends(get_session)]
Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/agents", response_model=Page[AgentOut])
async def list_agents(
    session: Session, limit: Limit = 20, cursor: str | None = None
) -> Page[AgentOut]:
    stmt = (
        select(Agent)
        .order_by(Agent.created_at.desc(), Agent.id.desc())
        .limit(limit + 1)
    )
    stmt = apply_cursor(stmt, Agent, cursor)
    rows = list((await session.scalars(stmt)).all())
    return Page(
        items=[AgentOut.model_validate(row) for row in rows[:limit]],
        next_cursor=page_cursor(rows, limit),
    )


@router.post("/agents", response_model=AgentOut, status_code=201)
async def create_agent_root(payload: AgentCreate, session: Session) -> AgentOut:
    agent = await create_agent(session, payload)
    return AgentOut.model_validate(agent)


@router.get("/agents/{agent_id}", response_model=AgentOut)
async def get_agent(agent_id: uuid.UUID, session: Session) -> AgentOut:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    return AgentOut.model_validate(agent)


@router.patch("/agents/{agent_id}", response_model=AgentOut)
async def patch_agent(agent_id: uuid.UUID, payload: AgentPatch, session: Session) -> AgentOut:
    agent = await update_agent(session, agent_id, payload)
    return AgentOut.model_validate(agent)


@router.get("/agents/{agent_id}/versions", response_model=Page[AgentVersionOut])
async def list_agent_versions(
    agent_id: uuid.UUID,
    session: Session,
    limit: Limit = 20,
    cursor: str | None = None,
    status: str | None = Query(default=None, pattern=r"^[a-z_]+$"),
) -> Page[AgentVersionOut]:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)

    stmt = select(AgentVersion).where(AgentVersion.agent_id == agent_id)
    if status:
        stmt = stmt.where(AgentVersion.status == status)
    stmt = stmt.order_by(AgentVersion.created_at.desc(), AgentVersion.id.desc()).limit(limit + 1)
    stmt = apply_cursor(stmt, AgentVersion, cursor)
    rows = list((await session.scalars(stmt)).all())
    return Page(
        items=[AgentVersionOut.model_validate(row) for row in rows[:limit]],
        next_cursor=page_cursor(rows, limit),
    )


@router.get("/versions/{version_id}", response_model=AgentVersionOut)
async def get_version(version_id: uuid.UUID, session: Session) -> AgentVersionOut:
    version = await session.get(AgentVersion, version_id)
    if version is None:
        raise AppError("NOT_FOUND", f"version {version_id} not found", status_code=404)
    return AgentVersionOut.model_validate(version)


@router.delete("/agents/{agent_id}", status_code=204)
async def delete_agent_root(agent_id: uuid.UUID, session: Session) -> Response:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)

    versions = list(
        (await session.scalars(select(AgentVersion).where(AgentVersion.agent_id == agent_id))).all()
    )
    version_ids = [item.id for item in versions]
    draft = await session.scalar(select(Draft).where(Draft.agent_id == agent_id))
    sessions = list(
        (await session.scalars(select(BuilderSession).where(BuilderSession.agent_id == agent_id))).all()
    )
    session_ids = [item.id for item in sessions]
    threads = list(
        (await session.scalars(select(ThreadMap).where(ThreadMap.agent_id == agent_id))).all()
    )
    thread_ids = [item.id for item in threads]
    runs = (
        list((await session.scalars(select(RunMap).where(RunMap.thread_map_id.in_(thread_ids)))).all())
        if thread_ids
        else []
    )
    run_ids = [item.id for item in runs]
    verifications = list(
        (await session.scalars(select(VerificationRun).where(VerificationRun.agent_id == agent_id))).all()
    )
    verification_ids = [item.id for item in verifications]

    if verification_ids:
        await session.execute(
            delete(VerificationCase).where(VerificationCase.run_id.in_(verification_ids))
        )
        await session.execute(
            delete(VerificationRun).where(VerificationRun.id.in_(verification_ids))
        )
    if run_ids:
        await session.execute(delete(RunMap).where(RunMap.id.in_(run_ids)))
    if thread_ids:
        await session.execute(delete(ThreadMap).where(ThreadMap.id.in_(thread_ids)))
    await session.execute(delete(Release).where(Release.agent_id == agent_id))
    if version_ids:
        await session.execute(delete(Build).where(Build.agent_version_id.in_(version_ids)))
        await session.execute(
            delete(GraphSnapshot).where(GraphSnapshot.agent_version_id.in_(version_ids))
        )
        await session.execute(
            delete(RuntimeInstance).where(RuntimeInstance.agent_version_id.in_(version_ids))
        )
    if session_ids:
        await session.execute(delete(BuilderMessage).where(BuilderMessage.session_id.in_(session_ids)))
        await session.execute(delete(BuilderSession).where(BuilderSession.id.in_(session_ids)))
    snapshot_conditions = []
    if draft is not None:
        snapshot_conditions.append(WorkspaceSnapshot.draft_id == draft.id)
    if session_ids:
        snapshot_conditions.append(WorkspaceSnapshot.session_id.in_(session_ids))
    if snapshot_conditions:
        await session.execute(delete(WorkspaceSnapshot).where(or_(*snapshot_conditions)))
    await session.execute(
        delete(Secret).where(Secret.name.like(f"agent_env.{agent_id}.%"))
    )
    if draft is not None:
        await session.execute(delete(Draft).where(Draft.id == draft.id))
    if version_ids:
        await session.execute(delete(AgentVersion).where(AgentVersion.id.in_(version_ids)))
    await session.delete(agent)
    await session.commit()

    try:
        await cleanup_agent_resources(
            agent_id, version_ids, draft.workspace if draft else None
        )
    except Exception:  # noqa: BLE001 - 清理失败不应回滚已删除的数据
        pass
    return Response(status_code=204)
