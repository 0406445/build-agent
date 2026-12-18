#!/usr/bin/env python3
"""清理孤儿资源：没有对应 Agent/Version 的镜像、容器、草稿库、工作区。

用法（从 apps/api 运行，复用后端依赖）：
    cd apps/api && uv run python ../../scripts/gc.py --dry-run
    cd apps/api && uv run python ../../scripts/gc.py

只清理：
- agent-builder/agent:<agent-slug>-v<number>-<short-id> 镜像（兼容旧 UUID tag / builder-agent:<id>）
- agent-builder-agents-{prod,draft}-<short> 容器（兼容旧 agent-builder-aegra-* / builder-aegra-*）
- aegra_draft_<short> 数据库
- workspaces/<agent_id> 目录
不会动 aegra 主库、不会动其他项目容器。
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import uuid
from pathlib import Path

import asyncpg
from sqlalchemy.engine import make_url

from app.core.config import get_settings


async def _cmd(*args: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    out, _ = await proc.communicate()
    return proc.returncode or 0, out.decode(errors="replace")


def _dsn(db: str | None = None) -> str:
    url = make_url(get_settings().database_url)
    host = url.host or "localhost"
    port = url.port or 5432
    user = url.username or "builder"
    password = url.password or "builder"
    database = db or (url.database or "builder")
    return f"postgresql://{user}:{password}@{host}:{port}/{database}"


async def main(dry_run: bool) -> int:
    settings = get_settings()
    conn = await asyncpg.connect(_dsn())
    try:
        agents = {
            str(row["id"])
            for row in await conn.fetch("SELECT id FROM agent")
        }
        versions = {
            str(row["id"]): str(row["id"]).replace("-", "")[:8]
            for row in await conn.fetch("SELECT id FROM agent_version")
        }
        draft_dbs = {
            row["datname"]
            for row in await conn.fetch(
                "SELECT datname FROM pg_database WHERE datname LIKE 'aegra_draft_%'"
            )
        }
    finally:
        await conn.close()

    valid_shorts = set(versions.values())
    valid_version_ids = set(versions.keys())

    images: list[str] = []
    code, out = await _cmd(
        settings.docker_bin,
        "images",
        "--format",
        "{{.Repository}}:{{.Tag}}",
    )
    if code == 0:
        all_tags = set(out.splitlines())
        new_tags = sorted(
            tag for tag in all_tags if tag.startswith("agent-builder/agent:")
        )
        label_version: dict[str, str] = {}
        for tag in new_tags:
            inspect_code, inspect_out = await _cmd(
                settings.docker_bin,
                "image",
                "inspect",
                "-f",
                '{{index .Config.Labels "com.agent-builder.version-id"}}',
                tag,
            )
            version_id = inspect_out.strip() if inspect_code == 0 else ""
            if not version_id:
                # 兼容未打 label 的历史 UUID tag
                candidate = tag.split(":", 1)[1]
                if candidate in valid_version_ids:
                    version_id = candidate
            label_version[tag] = version_id
            if version_id not in valid_version_ids:
                images.append(tag)
        migrated_versions = {
            vid for vid in label_version.values() if vid in valid_version_ids
        }
        for line in all_tags:
            if line.startswith("builder-agent:"):
                version_id = line.split(":", 1)[1]
                # 旧命名：版本已删，或已迁移出可读的 agent-builder/agent 镜像，则清掉旧 tag
                if version_id not in valid_version_ids or version_id in migrated_versions:
                    images.append(line)

    containers: list[str] = []
    code, out = await _cmd(settings.docker_bin, "ps", "-a", "--format", "{{.Names}}")
    if code == 0:
        for line in out.splitlines():
            if not line.startswith(("agent-builder-agents-", "agent-builder-aegra-", "builder-aegra-")):
                continue
            short = line.rsplit("-", 1)[-1]
            if short not in valid_shorts:
                containers.append(line)

    orphan_dbs = sorted(
        db for db in draft_dbs if db.removeprefix("aegra_draft_") not in valid_shorts
    )

    workspace_root = Path(settings.workspaces_path)
    orphan_workspaces: list[Path] = []
    if workspace_root.is_dir():
        for path in workspace_root.iterdir():
            if not path.is_dir():
                continue
            if path.name in agents:
                continue
            try:
                uuid.UUID(path.name)
            except ValueError:
                continue
            orphan_workspaces.append(path)

    print(f"orphan images: {len(images)}")
    for item in images[:20]:
        print("  ", item)
    print(f"orphan containers: {len(containers)}")
    for item in containers[:20]:
        print("  ", item)
    print(f"orphan draft databases: {len(orphan_dbs)}")
    for item in orphan_dbs:
        print("  ", item)
    print(f"orphan workspaces: {len(orphan_workspaces)}")
    for item in orphan_workspaces:
        print("  ", item)

    if dry_run:
        print("dry-run: nothing removed")
        return 0

    removed = 0
    for name in containers:
        code, _ = await _cmd(settings.docker_bin, "rm", "-f", name)
        removed += 1 if code == 0 else 0

    for image in images:
        code, _ = await _cmd(settings.docker_bin, "rmi", "-f", image)
        removed += 1 if code == 0 else 0

    if orphan_dbs:
        admin = await asyncpg.connect(_dsn("postgres"))
        try:
            for db in orphan_dbs:
                await admin.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname=$1 AND pid <> pg_backend_pid()",
                    db,
                )
                await admin.execute(f'DROP DATABASE IF EXISTS "{db}"')
                removed += 1
        finally:
            await admin.close()

    for path in orphan_workspaces:
        shutil.rmtree(path, ignore_errors=True)
        removed += 1

    print(f"removed: {removed}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.dry_run)))
