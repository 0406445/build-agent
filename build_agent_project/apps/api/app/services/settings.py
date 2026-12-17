"""设置：模型 Provider / 密钥。密文用 Fernet 加密后落 secret 表。"""

from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timezone
from typing import Any

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models.secret import Secret

MODEL_PREFIX = "model."
MODEL_FIELDS = ("provider", "base_url", "model", "api_key")
AGENT_ENV_PREFIX = "agent_env."
AGENT_ENV_NAME_PATTERN = "^[A-Za-z_][A-Za-z0-9_]*$"
RESERVED_AGENT_ENV_NAMES = {
    "DATABASE_URL",
    "PORT",
    "HOST",
    "REDIS_BROKER_ENABLED",
    "OTEL_TARGETS",
    "WORKER_COUNT",
    "N_JOBS_PER_WORKER",
    "BG_JOB_TIMEOUT_SECS",
}


def _fernet() -> Fernet:
    digest = hashlib.sha256(get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise AppError(
            "VALIDATION_ERROR",
            "secret cannot be decrypted; SECRET_KEY may have changed",
            status_code=400,
        ) from exc


def mask(value: str) -> str:
    if len(value) <= 4:
        return "****"
    return f"****{value[-4:]}"


async def _get_secret(session: AsyncSession, name: str) -> Secret | None:
    return await session.scalar(select(Secret).where(Secret.name == name))


async def _upsert_secret(session: AsyncSession, name: str, value: str) -> Secret:
    secret = await _get_secret(session, name)
    if secret is None:
        secret = Secret(name=name, ciphertext=encrypt(value))
        session.add(secret)
    else:
        secret.ciphertext = encrypt(value)
        secret.updated_at = datetime.now(timezone.utc)
    return secret


async def resolved_model(session: AsyncSession) -> dict[str, str]:
    """环境变量打底，Settings 里保存的值覆盖；返回真实 key（不要回显给前端）。"""
    settings = get_settings()
    values: dict[str, str] = {
        "provider": settings.llm_provider or "ollama",
        "base_url": settings.llm_base_url or settings.ollama_base_url,
        "model": settings.llm_model or settings.ollama_model,
        "api_key": settings.llm_api_key or settings.ollama_api_key,
    }
    for field in MODEL_FIELDS:
        secret = await _get_secret(session, MODEL_PREFIX + field)
        if secret is None:
            continue
        value = decrypt(secret.ciphertext)
        if value:
            values[field] = value
    return values


async def model_config(session: AsyncSession) -> dict[str, Any]:
    values = await resolved_model(session)
    return {
        "provider": values["provider"],
        "base_url": values["base_url"],
        "model": values["model"],
        "has_key": bool(values["api_key"]),
    }


async def update_model_config(session: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
    for field in ("provider", "base_url", "model"):
        value = payload.get(field)
        if value:
            await _upsert_secret(session, MODEL_PREFIX + field, value)
    api_key = payload.get("api_key")
    if api_key:
        await _upsert_secret(session, MODEL_PREFIX + "api_key", api_key)
    await session.commit()
    return await model_config(session)


async def test_model_connection(session: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
    resolved = await resolved_model(session)
    provider = (payload.get("provider") or resolved["provider"]).lower()
    base_url = (payload.get("base_url") or resolved["base_url"]).rstrip("/")
    api_key = payload.get("api_key") or resolved["api_key"]

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    # Ollama 用 /api/tags；DeepSeek/OpenAI 兼容用 /models
    probe = f"{base_url}/api/tags" if provider == "ollama" else f"{base_url}/models"
    import time

    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(probe, headers=headers)
        latency = int((time.monotonic() - started) * 1000)
        if resp.status_code >= 400:
            return {"ok": False, "latency_ms": latency, "error": f"HTTP {resp.status_code}"}
        return {"ok": True, "latency_ms": latency, "error": None}
    except httpx.HTTPError as exc:
        latency = int((time.monotonic() - started) * 1000)
        return {"ok": False, "latency_ms": latency, "error": str(exc)}


def agent_env_secret_name(agent_id: Any, name: str) -> str:
    return f"{AGENT_ENV_PREFIX}{agent_id}.{name}"


async def list_agent_env(session: AsyncSession, agent_id: Any) -> list[dict[str, Any]]:
    prefix = f"{AGENT_ENV_PREFIX}{agent_id}."
    rows = list(
        (
            await session.scalars(
                select(Secret)
                .where(Secret.name.like(f"{prefix}%"))
                .order_by(Secret.name)
            )
        ).all()
    )
    return [
        {
            "name": row.name[len(prefix):],
            "masked": mask(decrypt(row.ciphertext)),
            "updated_at": row.updated_at,
        }
        for row in rows
    ]


async def upsert_agent_env(
    session: AsyncSession, agent_id: Any, name: str, value: str
) -> dict[str, Any]:
    if name in RESERVED_AGENT_ENV_NAMES:
        raise AppError(
            "VALIDATION_ERROR",
            f"env name {name} is reserved by the platform",
            status_code=400,
        )
    row = await _upsert_secret(session, agent_env_secret_name(agent_id, name), value)
    await session.commit()
    await session.refresh(row)
    return {"name": name, "masked": mask(value), "updated_at": row.updated_at}


async def delete_agent_env(session: AsyncSession, agent_id: Any, name: str) -> None:
    row = await _get_secret(session, agent_env_secret_name(agent_id, name))
    if row is None:
        raise AppError("NOT_FOUND", f"env {name} not found", status_code=404)
    await session.delete(row)
    await session.commit()


async def agent_env_values(session: AsyncSession, agent_id: Any) -> dict[str, str]:
    """返回某个 Agent 的全部环境变量明文（仅用于注入运行时容器，不要回显前端）。"""
    prefix = f"{AGENT_ENV_PREFIX}{agent_id}."
    rows = list(
        (
            await session.scalars(
                select(Secret).where(Secret.name.like(f"{prefix}%"))
            )
        ).all()
    )
    values: dict[str, str] = {}
    for row in rows:
        name = row.name[len(prefix):]
        if not name or name in RESERVED_AGENT_ENV_NAMES:
            continue
        try:
            values[name] = decrypt(row.ciphertext)
        except AppError:
            continue
    return values


async def list_secrets(session: AsyncSession) -> list[dict[str, Any]]:
    rows = list(
        (
            await session.scalars(
                select(Secret)
                .where(~Secret.name.like(f"{AGENT_ENV_PREFIX}%"))
                .order_by(Secret.name)
            )
        ).all()
    )
    return [
        {
            "name": row.name,
            "masked": mask(decrypt(row.ciphertext)),
            "updated_at": row.updated_at,
        }
        for row in rows
    ]


async def upsert_secret(session: AsyncSession, name: str, value: str) -> dict[str, Any]:
    await _upsert_secret(session, name, value)
    await session.commit()
    return {"name": name, "masked": mask(value)}


async def delete_secret(session: AsyncSession, name: str) -> None:
    secret = await _get_secret(session, name)
    if secret is None:
        raise AppError("NOT_FOUND", f"secret {name} not found", status_code=404)
    await session.delete(secret)
    await session.commit()


async def available_models(session: AsyncSession) -> dict[str, Any]:
    """列出 Provider 当前可用模型（Ollama /api/tags 或 OpenAI /models）。"""
    resolved = await resolved_model(session)
    provider = resolved["provider"]
    base_url = resolved["base_url"].rstrip("/")
    api_key = resolved["api_key"]
    probe = f"{base_url}/api/tags" if provider == "ollama" else f"{base_url}/models"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(probe, headers=headers)
    except httpx.HTTPError as exc:
        raise AppError("RUNTIME_UNAVAILABLE", f"cannot list models: {exc}", status_code=502) from exc
    if resp.status_code >= 400:
        raise AppError(
            "RUNTIME_UNAVAILABLE",
            f"model provider returned {resp.status_code}: {resp.text[:200]}",
            status_code=502,
        )
    payload = resp.json()
    if provider == "ollama":
        models = [{"id": m.get("name"), "name": m.get("name")} for m in payload.get("models", [])]
    else:
        models = [{"id": m.get("id"), "name": m.get("id")} for m in payload.get("data", [])]
    return {"provider": provider, "models": [m for m in models if m["id"]]}
