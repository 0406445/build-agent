"""召回测试 + 历史。"""

from __future__ import annotations

import time
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models import KB, RetrievalRun
from app.services.retrieval import retrieve

router = APIRouter(tags=["retrieval"])
Session = Annotated[AsyncSession, Depends(get_session)]


class RetrievalRequest(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=8, ge=1, le=50)
    engines: list[str] | None = None
    # R366 检索增强开关（默认全关，行为与旧版一致）
    rewrite: bool = False
    multi_query: bool = False
    hyde: bool = False
    compression: bool = False
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)
    # R378：精排 / 过滤 / 多轮指代消解
    rerank: bool = False
    rerank_top_n: int | None = Field(default=None, ge=1, le=100)
    filters: dict[str, Any] | None = None
    history: list[dict[str, str]] | None = None


class RetrievalResponse(BaseModel):
    query: str
    stages: dict[str, Any]
    latency_ms: int


class RetrievalRunOut(BaseModel):
    id: uuid.UUID
    kb_id: uuid.UUID
    query: str
    config: dict[str, Any]
    stages: dict[str, Any]
    latency_ms: int
    created_at: Any


@router.post("/kbs/{kb_id}/retrieval/test", response_model=RetrievalResponse)
async def retrieval_test(
    kb_id: uuid.UUID, payload: RetrievalRequest, session: Session
) -> RetrievalResponse:
    if await session.get(KB, kb_id) is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    stages, _, latency = await retrieve(
        session,
        str(kb_id),
        payload.query,
        payload.top_k,
        payload.engines,
        rewrite=payload.rewrite,
        multi_query=payload.multi_query,
        hyde=payload.hyde,
        compression=payload.compression,
        min_score=payload.min_score,
        rerank=payload.rerank,
        rerank_top_n=payload.rerank_top_n,
        filters=payload.filters,
        history=payload.history,
    )
    return RetrievalResponse(query=payload.query, stages=stages, latency_ms=latency)


@router.post("/kbs/{kb_id}/retrieval/runs", response_model=RetrievalRunOut, status_code=201)
async def save_retrieval_run(
    kb_id: uuid.UUID, payload: RetrievalRequest, session: Session
) -> RetrievalRunOut:
    if await session.get(KB, kb_id) is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    started = time.monotonic()
    stages, _, latency = await retrieve(
        session,
        str(kb_id),
        payload.query,
        payload.top_k,
        payload.engines,
        rewrite=payload.rewrite,
        multi_query=payload.multi_query,
        hyde=payload.hyde,
        compression=payload.compression,
        min_score=payload.min_score,
        rerank=payload.rerank,
        rerank_top_n=payload.rerank_top_n,
        filters=payload.filters,
        history=payload.history,
    )
    row = RetrievalRun(
        kb_id=kb_id,
        query=payload.query,
        config=payload.model_dump(),
        stages=stages,
        latency_ms=latency or int((time.monotonic() - started) * 1000),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return RetrievalRunOut(
        id=row.id,
        kb_id=row.kb_id,
        query=row.query,
        config=row.config,
        stages=row.stages,
        latency_ms=row.latency_ms,
        created_at=row.created_at,
    )


@router.get("/kbs/{kb_id}/retrieval/runs", response_model=list[RetrievalRunOut])
async def list_retrieval_runs(kb_id: uuid.UUID, session: Session) -> list[RetrievalRunOut]:
    rows = list(
        (
            await session.scalars(
                select(RetrievalRun)
                .where(RetrievalRun.kb_id == kb_id)
                .order_by(RetrievalRun.created_at.desc())
            )
        ).all()
    )
    return [
        RetrievalRunOut(
            id=row.id,
            kb_id=row.kb_id,
            query=row.query,
            config=row.config,
            stages=row.stages,
            latency_ms=row.latency_ms,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.get("/retrieval/runs/{run_id}", response_model=RetrievalRunOut)
async def get_retrieval_run(run_id: uuid.UUID, session: Session) -> RetrievalRunOut:
    row = await session.get(RetrievalRun, run_id)
    if row is None:
        raise AppError("NOT_FOUND", "retrieval run not found", status_code=404)
    return RetrievalRunOut(
        id=row.id,
        kb_id=row.kb_id,
        query=row.query,
        config=row.config,
        stages=row.stages,
        latency_ms=row.latency_ms,
        created_at=row.created_at,
    )
