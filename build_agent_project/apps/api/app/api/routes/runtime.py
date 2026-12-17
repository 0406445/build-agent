"""Agent 运行时资源读写。"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent, AgentVersion
from app.models.runtime import RuntimeInstance
from app.schemas.runtime import AgentEnvIn, AgentEnvOut, RuntimeConfig
from app.services.runtime_manager import stop_runtime
from app.services.settings import (
    delete_agent_env,
    list_agent_env,
    upsert_agent_env,
)

router = APIRouter(tags=["runtime"])

Session = Annotated[AsyncSession, Depends(get_session)]


def _defaults() -> RuntimeConfig:
    settings = get_settings()
    return RuntimeConfig(
        memory_mb=settings.runtime_memory_mb,
        cpu=settings.runtime_cpus,
        max_concurrency=settings.runtime_max_concurrency,
        idle_minutes=settings.runtime_idle_minutes,
    )


@router.get("/agents/{agent_id}/runtime-config", response_model=RuntimeConfig)
async def get_runtime_config(agent_id: uuid.UUID, session: Session) -> RuntimeConfig:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    base = _defaults()
    stored = agent.runtime_config or {}
    return RuntimeConfig(**{**base.model_dump(), **stored})


@router.put("/agents/{agent_id}/runtime-config", response_model=RuntimeConfig)
async def put_runtime_config(
    agent_id: uuid.UUID, payload: RuntimeConfig, session: Session
) -> RuntimeConfig:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    agent.runtime_config = payload.model_dump()
    await session.commit()
    return payload


async def _require_agent(session: AsyncSession, agent_id: uuid.UUID) -> Agent:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    return agent


async def _stop_agent_runtimes(session: AsyncSession, agent_id: uuid.UUID) -> None:
    """环境变量变更后停止旧运行时，下次运行/自测时按新 env 重建容器。"""
    rows = list(
        (
            await session.scalars(
                select(RuntimeInstance)
                .join(AgentVersion, AgentVersion.id == RuntimeInstance.agent_version_id)
                .where(
                    AgentVersion.agent_id == agent_id,
                    RuntimeInstance.status.in_(("starting", "ready", "unhealthy")),
                )
            )
        ).all()
    )
    for instance in rows:
        try:
            await stop_runtime(session, instance)
        except Exception:  # noqa: BLE001 - 停止失败不应阻断 env 保存
            continue


@router.get("/agents/{agent_id}/env", response_model=list[AgentEnvOut])
async def get_agent_env(agent_id: uuid.UUID, session: Session) -> list[AgentEnvOut]:
    await _require_agent(session, agent_id)
    return [AgentEnvOut(**item) for item in await list_agent_env(session, agent_id)]


@router.post(
    "/agents/{agent_id}/env",
    response_model=AgentEnvOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_agent_env(
    agent_id: uuid.UUID, payload: AgentEnvIn, session: Session
) -> AgentEnvOut:
    await _require_agent(session, agent_id)
    result = await upsert_agent_env(session, agent_id, payload.name, payload.value)
    await _stop_agent_runtimes(session, agent_id)
    return AgentEnvOut(**result)


@router.delete("/agents/{agent_id}/env/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_agent_env(
    agent_id: uuid.UUID, name: str, session: Session
) -> Response:
    await _require_agent(session, agent_id)
    await delete_agent_env(session, agent_id, name)
    await _stop_agent_runtimes(session, agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
