"""在版本镜像内读取 / 执行工具（CONTRACTS §7）。

API 进程不 import 用户代码：所有 introspection 都在一次性容器里完成。
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError
from app.models.agent import AgentVersion
from app.services.agent_image import image_ref, legacy_image_ref


class ToolError(Exception):
    pass


async def _run_quick(args: list[str], timeout: int) -> tuple[int, str]:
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


async def _docker_run(
    version: AgentVersion,
    agent_slug: str,
    args: list[str],
    timeout: int,
    network: str | None = None,
) -> tuple[int, str]:
    if version.image_digest is None:
        raise ToolError("version has no built image")
    settings = get_settings()
    image = image_ref(agent_slug, version.number, version.id)
    code, _ = await _run_quick(["image", "inspect", "-q", image], timeout=20)
    if code != 0:
        legacy = legacy_image_ref(version.id)
        code, _ = await _run_quick(["image", "inspect", "-q", legacy], timeout=20)
        if code == 0:
            image = legacy
    cmd = [
        settings.docker_bin,
        "run",
        "--rm",
        "--memory",
        "512m",
        "--pids-limit",
        "128",
    ]
    if network:
        cmd += ["--network", network]
    cmd += [image, "python", "/app/.builder_meta.py", *args]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise ToolError(f"tool command timed out after {timeout}s") from None
    return proc.returncode or 0, out.decode(errors="replace")


async def list_tools(version: AgentVersion, agent_slug: str) -> list[dict[str, Any]]:
    code, out = await _docker_run(version, agent_slug, ["tools"], timeout=30)
    if code != 0:
        raise ToolError(f"tools introspection failed: {out[-600:]}")
    try:
        payload = json.loads(out.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError) as exc:
        raise ToolError(f"invalid tools output: {out[-600:]}") from exc
    if not isinstance(payload, list):
        raise ToolError("tools output is not a list")
    return payload


async def test_tool(
    version: AgentVersion,
    agent_slug: str,
    tool: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    started = time.monotonic()
    request = json.dumps({"tool": tool, "args": args}, ensure_ascii=False)
    code, out = await _docker_run(
        version, agent_slug, ["test", request], timeout=30, network="bridge"
    )
    latency = int((time.monotonic() - started) * 1000)
    payload: dict[str, Any]
    try:
        payload = json.loads(out.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        payload = {"ok": False, "error": out[-600:] or f"exit {code}"}
    payload["latency_ms"] = latency
    return payload


def ensure_tools_error(exc: ToolError) -> AppError:
    return AppError("TOOL_ERROR", str(exc), status_code=422)
