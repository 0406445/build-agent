"""Agent 版本镜像回收策略。

保留：
- 所有 release 引用的镜像（active + archived，保证回滚可用）；
- 仍被 thread / 活跃 runtime 引用的镜像；
- 每个 Agent 最新 N 个带镜像的 draft 版本。

删除：
- 其它旧 draft 版本镜像；
- 版本已删除的孤儿镜像。
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.agent import Agent, AgentVersion
from app.models.release import Release
from app.models.runtime import RuntimeInstance, ThreadMap

REPO = "agent-builder/agent"
ACTIVE_RUNTIME_STATUSES = ("starting", "ready", "unhealthy")

_IMAGE_GC_LOCK = asyncio.Lock()


async def _docker(*args: str, timeout: int = 120) -> tuple[int, str]:
    settings = get_settings()
    proc = await asyncio.create_subprocess_exec(
        settings.docker_bin,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 1, "timeout"
    return proc.returncode or 0, out.decode(errors="replace")


async def prune_agent_images(
    session: AsyncSession,
    *,
    keep_drafts: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """按保留策略清理 `agent-builder/agent:<version_id>` 镜像。"""
    async with _IMAGE_GC_LOCK:
        return await _prune_agent_images(
            session, keep_drafts=keep_drafts, dry_run=dry_run
        )


async def _prune_agent_images(
    session: AsyncSession,
    *,
    keep_drafts: int | None,
    dry_run: bool,
) -> dict[str, Any]:
    settings = get_settings()
    keep_count = max(
        0,
        int(settings.image_keep_drafts if keep_drafts is None else keep_drafts),
    )

    code, out = await _docker(
        "images",
        "--format",
        "{{.Repository}}:{{.Tag}}",
    )
    if code != 0:
        raise RuntimeError(f"docker images failed: {out.strip()[-300:]}")

    tags = sorted(
        line.strip()
        for line in out.splitlines()
        if line.strip().startswith(f"{REPO}:")
    )
    tag_version_ids = {tag.split(":", 1)[1] for tag in tags}

    agents = {
        str(row.id): row.slug
        for row in (await session.scalars(select(Agent))).all()
    }
    versions = {
        str(row.id): row
        for row in (await session.scalars(select(AgentVersion))).all()
    }
    release_ids = {
        str(version_id)
        for version_id in (await session.scalars(select(Release.agent_version_id))).all()
    }
    thread_ids = {
        str(version_id)
        for version_id in (
            await session.scalars(select(ThreadMap.agent_version_id).distinct())
        ).all()
    }
    runtime_ids = {
        str(version_id)
        for version_id in (
            await session.scalars(
                select(RuntimeInstance.agent_version_id)
                .where(RuntimeInstance.status.in_(ACTIVE_RUNTIME_STATUSES))
                .distinct()
            )
        ).all()
    }

    # 只把 Docker 里真实存在镜像且不是 release 的版本作为 draft 保留候选；
    # 正在构建、尚未产生镜像的新版本不会顶掉上一版镜像。
    drafts_by_agent: dict[str, list[str]] = {}
    for version_id, version in versions.items():
        if version_id in release_ids or version_id not in tag_version_ids:
            continue
        drafts_by_agent.setdefault(str(version.agent_id), []).append(version_id)

    draft_keep_ids: set[str] = set()
    for version_ids in drafts_by_agent.values():
        version_ids.sort(
            key=lambda vid: (
                versions[vid].created_at,
                versions[vid].number,
            ),
            reverse=True,
        )
        draft_keep_ids.update(version_ids[:keep_count])

    keep_ids = release_ids | thread_ids | runtime_ids | draft_keep_ids
    keep_counts = {
        "release": len(release_ids),
        "draft": len(draft_keep_ids),
        "thread": len(thread_ids),
        "runtime": len(runtime_ids),
        "total": len(keep_ids),
    }

    to_remove: list[dict[str, str]] = []
    for tag in tags:
        version_id = tag.split(":", 1)[1]
        if version_id in keep_ids:
            continue
        version = versions.get(version_id)
        if version is None:
            reason = "版本已删除"
            slug = "?"
        else:
            slug = agents.get(str(version.agent_id), "?")
            reason = f"旧 draft (v{version.number}, {version.status})"
        to_remove.append({"tag": tag, "agent": slug, "reason": reason})

    removed = 0
    skipped: list[dict[str, str]] = []
    if not dry_run:
        for item in to_remove:
            code, out = await _docker("rmi", item["tag"])
            if code == 0:
                removed += 1
            else:
                error = out.strip().splitlines()[-1] if out.strip() else str(code)
                skipped.append({"tag": item["tag"], "error": error})

    return {
        "total_images": len(tags),
        "keep": keep_counts,
        "to_remove": to_remove,
        "removed": removed,
        "skipped": skipped,
        "dry_run": dry_run,
    }
