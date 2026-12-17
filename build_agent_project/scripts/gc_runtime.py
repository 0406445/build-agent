#!/usr/bin/env python3
"""运行时容器对账 / GC。

规则：
- active release 的 prod 容器：只要在运行就保留
- 旧版本 prod、draft、已退出/孤儿容器：超过 idle_minutes 或已退出则删除
- 删除后 runtime_instance.status=stopped；下次 Run/Debug 会按镜像自动重建
- DB 有记录但容器已不存在：标记 stopped

用法：
    cd apps/api && uv run python ../../scripts/gc_runtime.py --dry-run
    cd apps/api && uv run python ../../scripts/gc_runtime.py --idle-minutes 30
"""

from __future__ import annotations

import argparse
import asyncio
import re
from datetime import datetime, timezone

import asyncpg
from sqlalchemy.engine import make_url

from app.core.config import get_settings


def _dsn() -> str:
    url = make_url(get_settings().database_url)
    host = url.host or "localhost"
    port = url.port or 5432
    user = url.username or "builder"
    password = url.password or "builder"
    return f"postgresql://{user}:{password}@{host}:{port}/{url.database or 'builder'}"


async def _cmd(*args: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    out, _ = await proc.communicate()
    return proc.returncode or 0, out.decode(errors="replace")


async def main(dry_run: bool, idle_minutes: int) -> int:
    settings = get_settings()
    conn = await asyncpg.connect(_dsn())
    try:
        active_versions = {
            str(row["agent_version_id"])
            for row in await conn.fetch(
                "SELECT agent_version_id FROM release WHERE active = true"
            )
        }
        versions = {
            str(row["id"]).replace("-", "")[:8]: str(row["id"])
            for row in await conn.fetch("SELECT id FROM agent_version")
        }
        rows = await conn.fetch(
            "SELECT agent_version_id, kind, status, last_used_at, updated_at FROM runtime_instance"
        )
    finally:
        await conn.close()

    runtime = {
        (str(row["agent_version_id"]), str(row["kind"])): row
        for row in rows
    }

    code, out = await _cmd(
        settings.docker_bin, "ps", "-a", "--format", "{{.Names}}\t{{.State}}"
    )
    states: dict[str, str] = {}
    for line in out.splitlines():
        if "\t" not in line:
            continue
        name, state = line.split("\t", 1)
        if name.startswith(("agent-builder-agents-", "agent-builder-aegra-", "builder-aegra-")):
            states[name] = state

    now = datetime.now(timezone.utc)
    pattern = re.compile(r"^(?:agent-builder-(?:agents|aegra)-|builder-aegra-)(prod|draft)-([0-9a-f]{8})$")
    remove: list[tuple[str, str | None, str, str]] = []
    seen: set[tuple[str, str]] = set()

    for name, state in states.items():
        match = pattern.match(name)
        if not match:
            continue
        kind, short = match.groups()
        version_id = versions.get(short)
        if version_id is None:
            remove.append((name, None, kind, "orphan"))
            continue
        key = (version_id, kind)
        seen.add(key)
        row = runtime.get(key)

        if row is None:
            remove.append((name, version_id, kind, "no db row"))
            continue
        if state != "running":
            remove.append((name, version_id, kind, f"container {state}"))
            continue
        if kind == "prod" and version_id in active_versions:
            continue

        last = row["last_used_at"] or row["updated_at"]
        idle = (now - last).total_seconds() / 60
        if idle >= idle_minutes:
            remove.append((name, version_id, kind, f"idle {idle:.0f}m"))

    missing_rows = [key for key in runtime if key not in seen]

    print(
        f"runtime containers: {len(states)}, to remove: {len(remove)}, "
        f"db rows without container: {len(missing_rows)}, idle={idle_minutes}m"
    )
    for name, version_id, kind, reason in remove:
        print("  ", name, kind, version_id or "orphan", "-", reason)
    for version_id, kind in missing_rows:
        print("  ", "(missing)", kind, version_id, "- mark stopped")

    if dry_run:
        print("dry-run: nothing removed")
        return 0

    removed = 0
    for name, _version_id, _kind, _reason in remove:
        code, _ = await _cmd(settings.docker_bin, "rm", "-f", name)
        removed += 1 if code == 0 else 0

    conn = await asyncpg.connect(_dsn())
    try:
        for _name, version_id, kind, _reason in remove:
            if version_id is None:
                continue
            await conn.execute(
                "UPDATE runtime_instance SET status='stopped', updated_at=now() "
                "WHERE agent_version_id=$1 AND kind=$2",
                version_id,
                kind,
            )
        for version_id, kind in missing_rows:
            await conn.execute(
                "UPDATE runtime_instance SET status='stopped', updated_at=now() "
                "WHERE agent_version_id=$1 AND kind=$2",
                version_id,
                kind,
            )
    finally:
        await conn.close()

    print(f"removed: {removed}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--idle-minutes", type=int, default=None)
    args = parser.parse_args()
    idle = args.idle_minutes
    if idle is None:
        idle = get_settings().runtime_idle_minutes
    raise SystemExit(asyncio.run(main(args.dry_run, idle)))
