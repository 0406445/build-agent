"""删除 Agent 时清理外部资源：镜像、容器、草稿库、工作区。"""

from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path

import asyncpg
from sqlalchemy.engine import make_url

from app.core.config import get_settings

DOCKER_TIMEOUT = 120


async def _cmd(*args: str, timeout: int = DOCKER_TIMEOUT) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 1, "timeout"
    return proc.returncode or 0, out.decode(errors="replace")


def _admin_dsn() -> str:
    url = make_url(get_settings().database_url)
    host = url.host or "localhost"
    port = url.port or 5432
    user = url.username or "builder"
    password = url.password or "builder"
    return f"postgresql://{user}:{password}@{host}:{port}/postgres"


async def drop_draft_database(version_ids: list[uuid.UUID]) -> int:
    dsn = _admin_dsn()
    dropped = 0
    conn = await asyncpg.connect(dsn)
    try:
        for version_id in version_ids:
            name = f"aegra_draft_{str(version_id).replace('-', '')[:8]}"
            exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname=$1", name)
            if not exists:
                continue
            await conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname=$1 AND pid <> pg_backend_pid()",
                name,
            )
            await conn.execute(f'DROP DATABASE IF EXISTS "{name}"')
            dropped += 1
    finally:
        await conn.close()
    return dropped


def remove_attachments(agent_id: uuid.UUID) -> bool:
    root = Path(get_settings().attachments_path).resolve()
    target = (root / str(agent_id)).resolve()
    if not target.is_relative_to(root) or target == root:
        return False
    if not target.exists():
        return False
    shutil.rmtree(target, ignore_errors=True)
    return True


def remove_workspace(workspace: str | None) -> bool:
    if not workspace:
        return False
    root = Path(get_settings().workspaces_path).resolve()
    target = (root / workspace.split("/")[-1]).resolve()
    if not target.is_relative_to(root) or target == root:
        return False
    if not target.exists():
        return False
    shutil.rmtree(target, ignore_errors=True)
    return True


async def cleanup_agent_resources(
    agent_id: uuid.UUID,
    version_ids: list[uuid.UUID],
    workspace: str | None,
) -> dict[str, int]:
    docker = get_settings().docker_bin
    removed_images = 0
    removed_containers = 0

    for version_id in version_ids:
        short = str(version_id).replace("-", "")[:8]
        for kind in ("prod", "draft"):
            for name in (
                f"agent-builder-agents-{kind}-{short}",
                f"agent-builder-aegra-{kind}-{short}",
                f"builder-aegra-{kind}-{short}",  # 改名前存量
            ):
                code, _ = await _cmd(docker, "rm", "-f", name, timeout=60)
                if code == 0:
                    removed_containers += 1
        # 按构建时打的 version-id label 找镜像，兼容可读 tag / 旧 UUID tag
        code, out = await _cmd(
            docker,
            "images",
            "-q",
            "--filter",
            f"label=com.agent-builder.version-id={version_id}",
            timeout=60,
        )
        image_ids = sorted({item.strip() for item in out.splitlines() if item.strip()})
        if code == 0 and image_ids:
            code, _ = await _cmd(docker, "rmi", "-f", *image_ids, timeout=120)
            if code == 0:
                removed_images += len(image_ids)
        for image in (
            f"agent-builder/agent:{version_id}",
            f"builder-agent:{version_id}",  # 改名前存量
        ):
            code, _ = await _cmd(docker, "rmi", "-f", image, timeout=60)
            if code == 0:
                removed_images += 1

    dropped = await drop_draft_database(version_ids)
    workspace_removed = 1 if remove_workspace(workspace) else 0
    attachments_removed = 1 if remove_attachments(agent_id) else 0
    return {
        "images": removed_images,
        "containers": removed_containers,
        "databases": dropped,
        "workspaces": workspace_removed,
        "attachments": attachments_removed,
    }
