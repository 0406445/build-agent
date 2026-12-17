"""单租户可选鉴权：配置 CONTROL_PLANE_TOKEN 后要求 X-API-Key。"""

from __future__ import annotations

from fastapi import Header

from app.core.config import get_settings
from app.core.errors import AppError


async def require_token(x_api_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    if not settings.auth_enabled:
        return
    if x_api_key != settings.control_plane_token:
        raise AppError("UNAUTHORIZED", "invalid or missing X-API-Key", status_code=401)
