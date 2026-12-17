"""引擎列表与配置。"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.engines import get_engine, list_engines
from app.models import EngineConfig, KB

router = APIRouter(tags=["engines"])
Session = Annotated[AsyncSession, Depends(get_session)]


class EngineInfo(BaseModel):
    name: str
    capabilities: list[str]
    config_schema: dict[str, Any]


class EngineConfigIn(BaseModel):
    engine: str
    config: dict[str, Any] = {}
    enabled: bool = True


class EngineConfigOut(BaseModel):
    id: uuid.UUID
    kb_id: uuid.UUID
    engine: str
    config: dict[str, Any]
    enabled: bool


@router.get("/engines", response_model=list[EngineInfo])
async def engines() -> list[EngineInfo]:
    return [
        EngineInfo(
            name=cls.name,
            capabilities=sorted(c.value for c in cls.capabilities),
            config_schema=cls.config_model.model_json_schema(),
        )
        for cls in list_engines()
    ]


@router.get("/kbs/{kb_id}/engines", response_model=list[EngineConfigOut])
async def list_kb_engines(kb_id: uuid.UUID, session: Session) -> list[EngineConfigOut]:
    rows = list(
        (await session.scalars(select(EngineConfig).where(EngineConfig.kb_id == kb_id))).all()
    )
    return [EngineConfigOut.model_validate(r, from_attributes=True) for r in rows]


@router.put("/kbs/{kb_id}/engines", response_model=list[EngineConfigOut])
async def put_kb_engines(
    kb_id: uuid.UUID, payload: list[EngineConfigIn], session: Session
) -> list[EngineConfigOut]:
    if await session.get(KB, kb_id) is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    existing = list(
        (await session.scalars(select(EngineConfig).where(EngineConfig.kb_id == kb_id))).all()
    )
    for row in existing:
        await session.delete(row)
    for item in payload:
        session.add(
            EngineConfig(
                kb_id=kb_id, engine=item.engine, config=item.config, enabled=item.enabled
            )
        )
    await session.commit()
    rows = list(
        (await session.scalars(select(EngineConfig).where(EngineConfig.kb_id == kb_id))).all()
    )
    return [EngineConfigOut.model_validate(r, from_attributes=True) for r in rows]


@router.get("/kbs/{kb_id}/engines/health")
async def engines_health(kb_id: uuid.UUID, session: Session) -> list[dict[str, Any]]:
    rows = list(
        (await session.scalars(select(EngineConfig).where(EngineConfig.kb_id == kb_id))).all()
    )
    out = []
    for row in rows:
        try:
            health = await get_engine(row.engine, session=session).health()
            out.append({"engine": row.engine, "ok": health.ok, "message": health.message})
        except Exception as exc:  # noqa: BLE001
            out.append({"engine": row.engine, "ok": False, "message": str(exc)})
    return out
