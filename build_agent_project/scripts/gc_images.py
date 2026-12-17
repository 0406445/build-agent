#!/usr/bin/env python3
"""按保留策略清理 Agent 版本镜像。

默认保留：
- 所有 release 引用的镜像（active + archived，保证回滚可用）；
- 每个 Agent 最新一个 draft 版本的镜像（Builder 调试）；
- 仍被 thread / runtime 引用的镜像；
- 旧命名 builder-agent:<id> 中版本仍存在的 tag（交给 gc.py 迁移清理）。

删除：
- 既不是 release、也不是最新 draft、也没有 thread/runtime 引用的版本镜像。

用法（从 apps/api 运行，复用后端依赖）：
    cd apps/api && uv run python ../../scripts/gc_images.py --dry-run
    cd apps/api && uv run python ../../scripts/gc_images.py

不会动其他项目的镜像；不会动 aegra 主库/草稿库。
"""

from __future__ import annotations

import argparse
import asyncio
import asyncpg
from sqlalchemy.engine import make_url

from app.core.config import get_settings

REPO = "agent-builder/agent"


async def _cmd(*args: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    out, _ = await proc.communicate()
    return proc.returncode or 0, out.decode(errors="replace")


def _dsn() -> str:
    url = make_url(get_settings().database_url)
    host = url.host or "localhost"
    port = url.port or 5432
    user = url.username or "builder"
    password = url.password or "builder"
    database = url.database or "builder"
    return f"postgresql://{user}:{password}@{host}:{port}/{database}"


async def _load_state() -> tuple[dict[str, dict], dict[str, set[str]], dict[str, dict]]:
    conn = await asyncpg.connect(_dsn())
    try:
        agents = {
            str(row["id"]): {"slug": row["slug"]}
            for row in await conn.fetch("SELECT id, slug FROM agent")
        }
        versions = {
            str(row["id"]): {
                "agent_id": str(row["agent_id"]),
                "status": row["status"],
                "number": row["number"],
                "created_at": row["created_at"],
            }
            for row in await conn.fetch(
                "SELECT id, agent_id, status, number, created_at FROM agent_version"
            )
        }
        keep: dict[str, set[str]] = {
            "release": {
                str(row["agent_version_id"])
                for row in await conn.fetch("SELECT agent_version_id FROM release")
            },
            "thread": {
                str(row["agent_version_id"])
                for row in await conn.fetch(
                    "SELECT DISTINCT agent_version_id FROM thread_map"
                )
            },
            "runtime": {
                str(row["agent_version_id"])
                for row in await conn.fetch(
                    "SELECT DISTINCT agent_version_id FROM runtime_instance "
                    "WHERE status IN ('starting', 'ready')"
                )
            },
        }
    finally:
        await conn.close()
    return versions, keep, agents


async def main(dry_run: bool, keep_drafts: int) -> int:
    settings = get_settings()
    versions, keep, agents = await _load_state()

    released = keep["release"]
    # 每个 Agent 最新 N 个非 release 版本（draft 调试用）
    drafts_by_agent: dict[str, list[str]] = {}
    for version_id, info in versions.items():
        if version_id in released:
            continue
        drafts_by_agent.setdefault(info["agent_id"], []).append(version_id)
    for agent_id, version_ids in drafts_by_agent.items():
        version_ids.sort(
            key=lambda vid: versions[vid]["created_at"], reverse=True
        )
        keep.setdefault("draft", set()).update(version_ids[:keep_drafts])

    keep_ids = set().union(*keep.values())

    code, out = await _cmd(
        settings.docker_bin,
        "images",
        "--format",
        "{{.Repository}}:{{.Tag}}",
    )
    tags: list[str] = []
    if code == 0:
        for line in out.splitlines():
            if line.startswith(f"{REPO}:"):
                tags.append(line)

    to_remove: list[tuple[str, str, str]] = []
    for tag in tags:
        version_id = tag.split(":", 1)[1]
        if version_id in keep_ids:
            continue
        info = versions.get(version_id)
        if info is None:
            reason = "版本已删除"
            slug = "?"
        else:
            slug = agents.get(info["agent_id"], {}).get("slug", "?")
            reason = f"旧 draft (v{info['number']}, {info['status']})"
        to_remove.append((tag, slug, reason))

    print(f"agent images: {len(tags)}")
    print(
        "keep: "
        f"release={len(keep.get('release', set()))} "
        f"draft={len(keep.get('draft', set()))} "
        f"thread={len(keep.get('thread', set()))} "
        f"runtime={len(keep.get('runtime', set()))} "
        f"(去重后 {len(keep_ids)})"
    )
    print(f"to remove: {len(to_remove)}")
    for tag, slug, reason in sorted(to_remove):
        print(f"  {tag}  agent={slug}  {reason}")

    if dry_run:
        print("dry-run: nothing removed")
        return 0

    removed = 0
    for tag, _slug, _reason in to_remove:
        code, out = await _cmd(settings.docker_bin, "rmi", tag)
        if code == 0:
            removed += 1
        else:
            print(f"  skip {tag}: {out.strip().splitlines()[-1] if out.strip() else code}")
    print(f"removed: {removed}")
    return 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="按保留策略清理 Agent 版本镜像")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不删除")
    parser.add_argument(
        "--keep-drafts",
        type=int,
        default=3,
        help="每个 Agent 保留的最新 draft 版本数（默认 3）",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    raise SystemExit(asyncio.run(main(args.dry_run, max(0, args.keep_drafts))))
