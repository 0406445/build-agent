"""Agent 创建/更新业务逻辑。"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models.agent import Agent, AgentVersion, Draft
from app.schemas.agent import AgentCreate, AgentPatch


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug[:64] or "agent"


async def _slug_taken(session: AsyncSession, slug: str) -> bool:
    found = await session.scalar(select(Agent.id).where(Agent.slug == slug))
    return found is not None


async def _unique_slug(session: AsyncSession, base: str, explicit: bool) -> str:
    if explicit:
        if await _slug_taken(session, base):
            raise AppError("CONFLICT", f"slug '{base}' already exists", status_code=409)
        return base
    for n in range(1, 100):
        candidate = base if n == 1 else f"{base}-{n}"
        if not await _slug_taken(session, candidate):
            return candidate
    raise AppError("CONFLICT", "unable to allocate a unique slug", status_code=409)


def _workspace_path(agent_id: uuid.UUID) -> tuple[str, Path]:
    """返回（入库的相对路径，实际绝对路径）。"""
    relative = f"workspaces/{agent_id}"
    root = Path(get_settings().workspaces_path)
    return relative, root / str(agent_id)


async def create_agent(session: AsyncSession, payload: AgentCreate) -> Agent:
    name = payload.name.strip()
    if not name:
        raise AppError("VALIDATION_ERROR", "name must not be blank", status_code=400)

    explicit = payload.slug is not None
    slug = await _unique_slug(session, payload.slug or slugify(name), explicit=explicit)

    agent = Agent(name=name, slug=slug)
    session.add(agent)
    await session.flush()

    relative, absolute = _workspace_path(agent.id)
    draft = Draft(agent_id=agent.id, workspace=relative)
    version = AgentVersion(agent_id=agent.id, number=1, status="draft", source="local")
    session.add_all([draft, version])
    await session.commit()
    await session.refresh(agent)

    # 用最小模板初始化工作区（只有 agent/ 与配置文件）
    try:
        from pathlib import Path

        from app.services.code_source import copy_code_into_workspace
        from app.services.workspace import ensure_git

        template = Path(get_settings().template_path)
        if template.is_dir():
            copy_code_into_workspace(template, absolute)
            ensure_git(absolute, "init agent")
    except Exception:  # noqa: BLE001 - 初始化失败不阻塞创建，用户仍可手动上传
        pass

    return agent


async def update_agent(session: AsyncSession, agent_id: uuid.UUID, payload: AgentPatch) -> Agent:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    if payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise AppError("VALIDATION_ERROR", "name must not be blank", status_code=400)
        agent.name = name
    agent.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(agent)
    return agent
