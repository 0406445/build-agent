"""Builder sidecar 客户端：SSE 透传。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import AppError


async def health() -> dict[str, Any]:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get(f"{settings.builder_url.rstrip('/')}/health")
        return resp.json()
    except httpx.HTTPError as exc:
        raise AppError(
            "RUNTIME_UNAVAILABLE",
            f"builder sidecar unavailable: {exc}",
            status_code=502,
        ) from exc


async def stream_chat(
    workspace: str, message: str, session_id: str | None, request_id: str | None = None
) -> AsyncIterator[tuple[str, str]]:
    settings = get_settings()
    payload: dict[str, Any] = {"workspace": workspace, "message": message}
    if request_id:
        payload["request_id"] = request_id
    if session_id:
        payload["session_id"] = session_id
    if settings.builder_model:
        payload["model"] = settings.builder_model
    if settings.builder_agent:
        payload["agent"] = settings.builder_agent

    url = f"{settings.builder_url.rstrip('/')}/chat/stream"
    try:
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("POST", url, json=payload) as resp:
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode(errors="replace")
                    raise AppError(
                        "RUNTIME_UNAVAILABLE",
                        f"builder sidecar rejected: {resp.status_code} {body[:300]}",
                        status_code=502,
                    )
                event: str | None = None
                data: list[str] = []
                async for line in resp.aiter_lines():
                    if line == "":
                        if data:
                            yield event or "message", "\n".join(data)
                        event, data = None, []
                        continue
                    if line.startswith(":"):
                        continue
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data.append(line[5:].lstrip())
    except httpx.HTTPError as exc:
        raise AppError(
            "RUNTIME_UNAVAILABLE",
            f"builder sidecar stream failed: {exc}",
            status_code=502,
        ) from exc


async def cancel(request_id: str) -> bool:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.post(
                f"{settings.builder_url.rstrip('/')}/cancel", json={"request_id": request_id}
            )
        return bool(resp.json().get("cancelled"))
    except httpx.HTTPError:
        return False
