"""KB 路由。"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models import Agent, Chunk, EngineConfig, KB
from app.schemas.agent import AgentOut
from app.engines import get_engine
from app.schemas.kb import KBCreate, KBOut, KBPatch

router = APIRouter(prefix="/kbs", tags=["kb"])

Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("", response_model=list[KBOut])
async def list_kbs(session: Session) -> list[KBOut]:
    rows = list((await session.scalars(select(KB).order_by(KB.created_at.desc()))).all())
    return [KBOut.model_validate(row) for row in rows]


@router.post("", response_model=KBOut, status_code=201)
async def create_kb(payload: KBCreate, session: Session) -> KBOut:
    name = payload.name.strip()
    row = KB(name=name, description=payload.description.strip())
    session.add(row)
    await session.flush()
    # 知识库即 Agent：创建时自带一个默认问答 Agent
    session.add(Agent(name=name, kb_id=row.id))
    await session.commit()
    await session.refresh(row)
    return KBOut.model_validate(row)


@router.get("/{kb_id}/agent", response_model=AgentOut)
async def get_kb_agent(kb_id: uuid.UUID, session: Session) -> AgentOut:
    kb = await session.get(KB, kb_id)
    if kb is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    agent = await session.scalar(
        select(Agent).where(Agent.kb_id == kb_id).order_by(Agent.created_at)
    )
    if agent is None:
        agent = Agent(name=kb.name, kb_id=kb_id)
        session.add(agent)
        await session.commit()
        await session.refresh(agent)
    return AgentOut.model_validate(agent)


@router.get("/{kb_id}", response_model=KBOut)
async def get_kb(kb_id: uuid.UUID, session: Session) -> KBOut:
    row = await session.get(KB, kb_id)
    if row is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    return KBOut.model_validate(row)


@router.patch("/{kb_id}", response_model=KBOut)
async def patch_kb(kb_id: uuid.UUID, payload: KBPatch, session: Session) -> KBOut:
    row = await session.get(KB, kb_id)
    if row is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    if payload.name is not None:
        row.name = payload.name.strip()
        agent = await session.scalar(
            select(Agent).where(Agent.kb_id == kb_id).order_by(Agent.created_at)
        )
        if agent is not None:
            agent.name = row.name
    if payload.description is not None:
        row.description = payload.description.strip()
    await session.commit()
    await session.refresh(row)
    return KBOut.model_validate(row)


@router.delete("/{kb_id}", status_code=204)
async def delete_kb(kb_id: uuid.UUID, session: Session) -> None:
    row = await session.get(KB, kb_id)
    if row is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)

    chunks = list((await session.scalars(select(Chunk).where(Chunk.kb_id == kb_id))).all())
    chunk_ids = [str(chunk.id) for chunk in chunks]
    configs = list(
        (
            await session.scalars(
                select(EngineConfig).where(EngineConfig.kb_id == kb_id)
            )
        ).all()
    )
    for config in configs:
        try:
            await get_engine(config.engine, session=session).delete(str(kb_id), chunk_ids)
        except Exception:
            continue

    await session.delete(row)
    await session.commit()

    from pathlib import Path as _Path
    import shutil

    from app.core.config import get_settings

    root = _Path(get_settings().upload_dir).resolve()
    shutil.rmtree(root / str(kb_id), ignore_errors=True)
    data_root = root.parent
    for relative in (f"sag2/{kb_id}.db", f"pageindex/{kb_id}.json", f"graph/{kb_id}.json"):
        (data_root / relative).unlink(missing_ok=True)
