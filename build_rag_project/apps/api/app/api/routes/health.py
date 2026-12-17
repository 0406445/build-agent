"""健康检查。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import engine

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    env: str
    db: str


async def _db_ok() -> bool:
    try:
        async with asyncio.timeout(2):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    ok = await _db_ok()
    settings = get_settings()
    return HealthResponse(
        status="ok" if ok else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        env=settings.env,
        db="ok" if ok else "unavailable",
    )
