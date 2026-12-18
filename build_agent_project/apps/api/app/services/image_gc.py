"""Agent 版本镜像回收策略。

保留：
- 所有 release 引用的镜像（active + archived，保证回滚可用）；
- 仍被 thread / 活跃 runtime 引用的镜像；
- 每个 Agent 最新 N 个带镜像的 draft 版本。

删除：
- 其它旧 draft 版本镜像；
- 版本已删除的孤儿镜像。

另外会把历史 UUID tag 的保留镜像自动重标成可读 tag：
    agent-builder/agent:<agent-slug>-v<number>-<short-id>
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
from app.services.agent_image import REPO, image_ref, legacy_image_ref

CONTAINER_NAME_PREFIXES = (
    "agent-builder-agents-",
    "agent-builder-aegra-",
    "builder-aegra-",
)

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
    """按保留策略清理 Agent 版本镜像，并迁移旧 UUID tag 为可读 tag。"""
    async with _IMAGE_GC_LOCK:
        return await _prune_agent_images(
            session, keep_drafts=keep_drafts, dry_run=dry_run
        )


async def _resolve_version_id(
    tag: str,
    expected_refs: dict[str, str],
    legacy_refs: dict[str, str],
    known_versions: set[str],
) -> str | None:
    if tag in expected_refs:
        return expected_refs[tag]
    if tag in legacy_refs:
        return legacy_refs[tag]
    code, out = await _docker(
        "image",
        "inspect",
        "-f",
        '{{index .Config.Labels "com.agent-builder.version-id"}}',
        tag,
        timeout=30,
    )
    if code == 0:
        version_id = out.strip()
        if version_id in known_versions:
            return version_id
    return None


async def _cleanup_exited_runtime_containers() -> int:
    """清理已退出的旧 Agent 运行时容器，避免它们占用镜像引用导致 rmi 失败。"""
    code, out = await _docker(
        "ps",
        "-a",
        "--format",
        "{{.Names}}\t{{.Status}}",
        timeout=30,
    )
    if code != 0:
        return 0
    removed = 0
    for line in out.splitlines():
        if "\t" not in line:
            continue
        name, status = line.split("\t", 1)
        if not name.startswith(CONTAINER_NAME_PREFIXES):
            continue
        if status.startswith("Up") or status.startswith("running"):
            continue
        code, _ = await _docker("rm", "-f", name, timeout=60)
        if code == 0:
            removed += 1
    return removed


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

    agents = {
        str(row.id): row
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

    expected_refs: dict[str, str] = {}
    expected_ref_by_version: dict[str, str] = {}
    for version_id, version in versions.items():
        agent = agents.get(str(version.agent_id))
        slug = agent.slug if agent is not None else "agent"
        kind = "release" if version_id in release_ids else "draft"
        ref = image_ref(slug, version.number, version_id, kind)
        expected_refs[ref] = version_id
        expected_ref_by_version[version_id] = ref
        # 兼容刚发布/回滚但尚未改 tag 的另一种前缀
        other_kind = "draft" if kind == "release" else "release"
        expected_refs.setdefault(
            image_ref(slug, version.number, version_id, other_kind), version_id
        )
    legacy_refs = {legacy_image_ref(version_id): version_id for version_id in versions}

    resolved: dict[str, str | None] = {}
    for tag in tags:
        resolved[tag] = await _resolve_version_id(
            tag, expected_refs, legacy_refs, set(versions)
        )

    image_version_ids = {vid for vid in resolved.values() if vid is not None}

    # 只把 Docker 里真实存在镜像且不是 release 的版本作为 draft 保留候选；
    # 正在构建、尚未产生镜像的新版本不会顶掉上一版镜像。
    drafts_by_agent: dict[str, list[str]] = {}
    for version_id in image_version_ids:
        if version_id in release_ids:
            continue
        version = versions[version_id]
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
    to_retag: list[dict[str, str]] = []
    for tag in tags:
        version_id = resolved[tag]
        if version_id in keep_ids:
            expected = expected_ref_by_version.get(version_id)
            if expected and tag != expected:
                version = versions[version_id]
                owner = agents.get(str(version.agent_id))
                to_retag.append(
                    {
                        "from": tag,
                        "to": expected,
                        "agent": owner.slug if owner is not None else "?",
                        "reason": f"旧 tag -> 可读 tag (v{version.number})",
                    }
                )
            continue
        version = versions.get(version_id) if version_id else None
        if version is None:
            reason = "版本已删除"
            slug = "?"
        else:
            slug = agents.get(str(version.agent_id)).slug if str(version.agent_id) in agents else "?"
            reason = f"旧 draft (v{version.number}, {version.status})"
        to_remove.append({"tag": tag, "agent": slug, "reason": reason})

    retagged = 0
    containers_removed = 0
    skipped: list[dict[str, str]] = []
    if not dry_run:
        if to_retag or to_remove:
            containers_removed = await _cleanup_exited_runtime_containers()
        for item in to_retag:
            code, out = await _docker("tag", item["from"], item["to"])
            if code != 0:
                error = out.strip().splitlines()[-1] if out.strip() else str(code)
                skipped.append({"tag": item["from"], "error": f"retag failed: {error}"})
                continue
            code, out = await _docker("rmi", item["from"])
            if code == 0:
                retagged += 1
            else:
                error = out.strip().splitlines()[-1] if out.strip() else str(code)
                skipped.append({"tag": item["from"], "error": f"untag failed: {error}"})

    removed = 0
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
        "to_retag": to_retag,
        "removed": removed,
        "retagged": retagged,
        "containers_removed": containers_removed,
        "skipped": skipped,
        "dry_run": dry_run,
    }
