"""发布 / 回滚（CONTRACTS §2.5 / §3.2）。

不变量：
- 只有 draft_validated 可以 publish；
- 同一 Agent 只能有一个 active release（DB 部分唯一索引兜底）；
- release 记录不可变，只切换 active；
- 回滚不重建镜像、不重启运行中的容器。
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models.agent import Agent, AgentVersion
from app.models.release import Release
from app.models.runtime import RuntimeInstance
from app.services.agent_image import image_ref, legacy_image_ref
from app.services.runtime_manager import _docker, stop_runtime


async def _lock_agent(session: AsyncSession, agent_id: uuid.UUID) -> Agent:
    agent = await session.scalar(
        select(Agent).where(Agent.id == agent_id).with_for_update()
    )
    if agent is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    return agent


async def _stop_prod_runtime(session: AsyncSession, version_id: uuid.UUID) -> None:
    instance = await session.scalar(
        select(RuntimeInstance).where(
            RuntimeInstance.agent_version_id == version_id,
            RuntimeInstance.kind == "prod",
        )
    )
    if instance is None or instance.status == "stopped":
        return
    try:
        await stop_runtime(session, instance)
    except Exception:  # noqa: BLE001 - 停旧容器失败不影响发布
        pass


async def _retag_release_image(
    session: AsyncSession, agent: Agent, version: AgentVersion
) -> None:
    """发布/回滚时把 draft 镜像 tag 迁移为 release 前缀（失败不影响发布）。"""
    if version.image_digest is None:
        return
    try:
        target = image_ref(agent.slug, version.number, version.id, "release")
        code, _ = await _docker("image", "inspect", "-q", target, timeout=20)
        if code == 0:
            return
        sources = [
            image_ref(agent.slug, version.number, version.id, "draft"),
            legacy_image_ref(version.id),
        ]
        for source in sources:
            code, _ = await _docker("image", "inspect", "-q", source, timeout=20)
            if code != 0:
                continue
            code, _ = await _docker("tag", source, target, timeout=30)
            if code == 0:
                await _docker("rmi", source, timeout=30)
            return
    except Exception:  # noqa: BLE001 - 镜像 retag 失败不影响发布
        return


async def _active_release(session: AsyncSession, agent_id: uuid.UUID) -> Release | None:
    return await session.scalar(
        select(Release).where(Release.agent_id == agent_id, Release.active.is_(True))
    )


async def publish(
    session: AsyncSession,
    agent_id: uuid.UUID,
    version_id: uuid.UUID,
    note: str | None,
) -> Release:
    agent = await _lock_agent(session, agent_id)

    version = await session.get(AgentVersion, version_id)
    if version is None or version.agent_id != agent_id:
        raise AppError("NOT_FOUND", "version not found for this agent", status_code=404)
    if version.status != "draft_validated":
        raise AppError(
            "PUBLISH_REQUIRES_VALIDATION",
            f"version {version.number} is {version.status}; only draft_validated can be published",
            status_code=409,
        )

    current = await _active_release(session, agent_id)
    previous_version_id = current.agent_version_id if current is not None else None
    if current is not None:
        current.active = False
        current_version = await session.get(AgentVersion, current.agent_version_id)
        if current_version is not None and current_version.status == "published":
            current_version.status = "archived"

    release = Release(
        agent_id=agent_id,
        agent_version_id=version.id,
        active=True,
        note=note,
    )
    version.status = "published"
    session.add(release)
    await session.commit()
    await session.refresh(release)
    await _retag_release_image(session, agent, version)
    if previous_version_id and previous_version_id != version.id:
        await _stop_prod_runtime(session, previous_version_id)
    return release


async def rollback(
    session: AsyncSession, agent_id: uuid.UUID, release_id: uuid.UUID
) -> Release:
    await _lock_agent(session, agent_id)

    target = await session.get(Release, release_id)
    if target is None or target.agent_id != agent_id:
        raise AppError("NOT_FOUND", "release not found for this agent", status_code=404)
    if target.active:
        raise AppError("CONFLICT", "release is already active", status_code=409)

    current = await _active_release(session, agent_id)
    previous_version_id = current.agent_version_id if current is not None else None
    if current is not None:
        current.active = False
        current_version = await session.get(AgentVersion, current.agent_version_id)
        if current_version is not None and current_version.status == "published":
            current_version.status = "archived"

    target.active = True
    target_version = await session.get(AgentVersion, target.agent_version_id)
    if target_version is not None:
        target_version.status = "published"
    await session.commit()
    await session.refresh(target)
    if target_version is not None:
        agent = await session.get(Agent, agent_id)
        if agent is not None:
            await _retag_release_image(session, agent, target_version)
    if previous_version_id and previous_version_id != target.agent_version_id:
        await _stop_prod_runtime(session, previous_version_id)
    return target


async def get_active(session: AsyncSession, agent_id: uuid.UUID) -> Release | None:
    return await _active_release(session, agent_id)
