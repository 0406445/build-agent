"""工具路由（CONTRACTS §2.7）。工具来自 active release 的版本镜像。"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent, AgentVersion
from app.models.release import Release
from app.schemas.tool import ToolInfoOut, ToolTestRequest, ToolTestResult
from app.services.tools import ToolError, ensure_tools_error, list_tools, test_tool

router = APIRouter(tags=["tools"])

Session = Annotated[AsyncSession, Depends(get_session)]


async def _release_context(
    session: AsyncSession, agent_id: uuid.UUID
) -> tuple[Agent, AgentVersion]:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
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
    return agent, version


@router.get("/agents/{agent_id}/tools", response_model=list[ToolInfoOut])
async def get_tools(agent_id: uuid.UUID, session: Session) -> list[ToolInfoOut]:
    agent, version = await _release_context(session, agent_id)
    try:
        payload = await list_tools(version, agent.slug)
    except ToolError as exc:
        raise ensure_tools_error(exc) from exc
    return [ToolInfoOut(**item) for item in payload]


@router.post("/agents/{agent_id}/tools/test", response_model=ToolTestResult)
async def run_tool_test(
    agent_id: uuid.UUID, payload: ToolTestRequest, session: Session
) -> ToolTestResult:
    agent, version = await _release_context(session, agent_id)
    try:
        result = await test_tool(version, agent.slug, payload.tool, payload.args)
    except ToolError as exc:
        raise ensure_tools_error(exc) from exc
    return ToolTestResult(**result)
