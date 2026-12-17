"""Aegra 容器生命周期（CONTRACTS §8）。

- 每个 Agent 版本一个容器；
- prod 用 database `aegra`，draft 用 `aegra_draft_<short>`；
- 只在 thread 创建时按需启动；发布/回滚不动容器。
"""

from __future__ import annotations

import asyncio
import socket
import uuid
from datetime import datetime, timezone

import asyncpg
import httpx
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models.agent import Agent, AgentVersion
from app.models.runtime import RuntimeInstance

INTERNAL_PORT = 2026


class RuntimeErrorApp(AppError):
    def __init__(self, message: str) -> None:
        super().__init__("RUNTIME_UNAVAILABLE", message, status_code=502)


def _urls() -> tuple[str, str, str]:
    """返回 (admin_dsn, base_pg_url, host_for_container)。"""
    settings = get_settings()
    url = make_url(settings.database_url)
    host = url.host or "localhost"
    port = url.port or 5432
    user = url.username or "builder"
    password = url.password or "builder"
    admin = f"postgresql://{user}:{password}@{host}:{port}/postgres"
    base = f"postgresql://{user}:{password}@{{host}}:{port}"
    container_host = "host.docker.internal" if host in {"localhost", "127.0.0.1"} else host
    return admin, base, container_host


def database_name(version_id: uuid.UUID, kind: str) -> str:
    if kind == "prod":
        return "aegra"
    return f"aegra_draft_{str(version_id).replace('-', '')[:8]}"


async def ensure_database(version_id: uuid.UUID, kind: str) -> str:
    admin, _base, _host = _urls()
    name = database_name(version_id, kind)
    conn = await asyncpg.connect(admin)
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{name}"')
    finally:
        await conn.close()
    return name


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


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
        raise RuntimeErrorApp(f"docker {' '.join(args)} timed out") from None
    return proc.returncode or 0, out.decode(errors="replace")


async def _container_running(name: str) -> bool:
    code, out = await _docker("inspect", "-f", "{{.State.Running}}", name, timeout=20)
    return code == 0 and out.strip() == "true"


async def _wait_ready(base_url: str, timeout: int) -> bool:
    deadline = asyncio.get_event_loop().time() + timeout
    async with httpx.AsyncClient(timeout=3) as client:
        while asyncio.get_event_loop().time() < deadline:
            try:
                resp = await client.get(f"{base_url}/health")
                if resp.status_code == 200:
                    return True
            except httpx.HTTPError:
                pass
            await asyncio.sleep(1.5)
    return False


async def start_runtime(
    session: AsyncSession, version: AgentVersion, kind: str = "prod"
) -> RuntimeInstance:
    settings = get_settings()
    short = str(version.id).replace("-", "")[:8]
    container = f"agent-builder-agents-{kind}-{short}"

    agent = await session.get(Agent, version.agent_id)
    cfg = (agent.runtime_config if agent is not None else None) or {}
    memory_mb = int(cfg.get("memory_mb") or settings.runtime_memory_mb)
    cpus = float(cfg.get("cpu") or settings.runtime_cpus)
    concurrency = int(cfg.get("max_concurrency") or settings.runtime_max_concurrency)

    instance = await session.scalar(
        select(RuntimeInstance).where(
            RuntimeInstance.agent_version_id == version.id,
            RuntimeInstance.kind == kind,
        )
    )
    if instance is not None and instance.status == "ready" and await _container_running(container):
        instance.last_used_at = datetime.now(timezone.utc)
        await session.commit()
        return instance

    if version.image_digest is None:
        raise RuntimeErrorApp("version has no built image")

    db_name = await ensure_database(version.id, kind)
    _admin, base, container_host = _urls()
    db_url = base.format(host=container_host) + f"/{db_name}"

    # 模型配置以 Settings 里保存的值为准，环境变量打底
    from app.services.settings import resolved_model, agent_env_values

    model = await resolved_model(session)
    agent_env = await agent_env_values(session, version.agent_id)

    # 旧容器残留先清掉（含历史命名）
    for stale in (
        container,
        f"agent-builder-aegra-{kind}-{short}",
        f"builder-aegra-{kind}-{short}",
    ):
        await _docker("rm", "-f", stale, timeout=30)
    port = _free_port()
    env = {
        "DATABASE_URL": db_url,
        "PORT": str(INTERNAL_PORT),
        "HOST": "0.0.0.0",
        "REDIS_BROKER_ENABLED": "false",
        "OTEL_TARGETS": "",
        "LLM_PROVIDER": model["provider"],
        "LLM_BASE_URL": model["base_url"],
        "LLM_API_KEY": model["api_key"],
        "LLM_MODEL": model["model"],
        # 兼容只读 OLLAMA_* 的旧模板
        "OLLAMA_BASE_URL": model["base_url"],
        "OLLAMA_API_KEY": model["api_key"],
        "OLLAMA_MODEL": model["model"],
        # 单实例并发：WORKER_COUNT * N_JOBS_PER_WORKER
        "WORKER_COUNT": "1",
        "N_JOBS_PER_WORKER": str(concurrency),
        "BG_JOB_TIMEOUT_SECS": "1800",
    }
    # 用户自定义密钥（/api/settings/secrets，排除 model.* 模型配置）注入运行时环境变量，
    # 供 Agent 工具对接外部服务（例如 RAG Studio 的 RAG_API_BASE / RAG_KB_ID / RAG_AGENT_ID / RAG_API_KEY）。
    from app.models.secret import Secret
    from app.services.settings import decrypt

    user_secrets = list(
        (
            await session.scalars(
                select(Secret).where(
                    ~Secret.name.like("model.%"),
                    ~Secret.name.like("agent_env.%"),
                )
            )
        ).all()
    )
    for row in user_secrets:
        name = row.name or ""
        if not name or not name.replace("_", "").isalnum() or name[0].isdigit():
            continue
        try:
            env[name] = decrypt(row.ciphertext)
        except AppError:
            continue
    # Agent 级环境变量优先级最高，覆盖同名全局密钥
    for name, value in agent_env.items():
        if name and name.replace("_", "").isalnum() and not name[0].isdigit():
            env[name] = value
    args = [
        "run",
        "-d",
        "--name",
        container,
        "-p",
        f"127.0.0.1:{port}:{INTERNAL_PORT}",
        "--memory",
        f"{memory_mb}m",
        "--memory-swap",
        f"{memory_mb}m",
        "--cpus",
        str(cpus),
        "--pids-limit",
        str(settings.runtime_pids_limit),
        "--label",
        "com.agent-builder.top=agent-builder",
        "--label",
        "com.agent-builder.group=agents",
        "--label",
        "com.agent-builder.stack=agent",
        "--label",
        "com.agent-builder.component=aegra",
        "--label",
        "com.agent-builder.managed-by=control-plane",
        "--label",
        f"com.agent-builder.agent-id={version.agent_id}",
        "--label",
        f"com.agent-builder.version-id={version.id}",
        "--label",
        f"com.agent-builder.kind={kind}",
        # 让 Docker Desktop 把所有 agent 收进 agent-builder 顶层组
        "--label",
        "com.docker.compose.project=agent-builder",
        "--label",
        f"com.docker.compose.service=agents-{kind}-{short}",
        "--label",
        "com.docker.compose.oneoff=False",
        "--label",
        "com.docker.compose.container-number=1",
    ]
    if settings.aegra_docker_network:
        args += ["--network", settings.aegra_docker_network]
    for key, value in env.items():
        args += ["-e", f"{key}={value}"]
    args += [f"agent-builder/agent:{version.id}", "aegra", "serve"]

    code, out = await _docker(*args, timeout=120)
    if code != 0:
        raise RuntimeErrorApp(f"failed to start aegra container: {out[-800:]}")

    container_id = out.strip()[:64]
    base_url = f"http://127.0.0.1:{port}"

    if instance is None:
        instance = RuntimeInstance(
            agent_version_id=version.id,
            kind=kind,
            container_id=container_id,
            base_url=base_url,
            status="starting",
        )
        session.add(instance)
    else:
        instance.container_id = container_id
        instance.base_url = base_url
        instance.status = "starting"
        instance.updated_at = datetime.now(timezone.utc)
    await session.commit()

    ready = await _wait_ready(base_url, settings.runtime_ready_timeout)
    if not ready:
        _code, logs = await _docker("logs", "--tail", "80", container, timeout=30)
        instance.status = "failed"
        instance.updated_at = datetime.now(timezone.utc)
        await session.commit()
        raise RuntimeErrorApp(f"aegra did not become ready: {logs[-800:]}")

    instance.status = "ready"
    instance.updated_at = datetime.now(timezone.utc)
    instance.last_used_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(instance)
    return instance


async def stop_runtime(session: AsyncSession, instance: RuntimeInstance) -> RuntimeInstance:
    short = str(instance.agent_version_id).replace("-", "")[:8]
    for stale in (
        f"agent-builder-agents-{instance.kind}-{short}",
        f"agent-builder-aegra-{instance.kind}-{short}",
        f"builder-aegra-{instance.kind}-{short}",  # 改名前存量
    ):
        await _docker("rm", "-f", stale, timeout=60)
    instance.status = "stopped"
    instance.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(instance)
    return instance


async def get_runtime(
    session: AsyncSession, version_id: uuid.UUID, kind: str
) -> RuntimeInstance | None:
    return await session.scalar(
        select(RuntimeInstance).where(
            RuntimeInstance.agent_version_id == version_id,
            RuntimeInstance.kind == kind,
        )
    )
