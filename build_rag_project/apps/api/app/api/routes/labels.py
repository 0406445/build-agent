"""标注路由（CONTRACTS §1.3）：LLM 自动标注 + 人工审核 + R369 标注体系。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models import Chunk, Document, Label
from app.schemas.label import (
    LabelBulkRequest,
    LabelBulkResult,
    LabelConsistencyOut,
    LabelOut,
    LabelPatch,
    LabelSchemaOut,
    LabelStatus,
    LabelTargetType,
)
from app.services.retrieval import clear_retrieval_cache
from app.services.labeling import (
    auto_label_chunk,
    auto_label_document,
    generate_chunk_qa,
    label_consistency,
    label_schema,
    label_snapshot,
    record_label_history,
)

router = APIRouter(tags=["labels"])
Session = Annotated[AsyncSession, Depends(get_session)]
ReviewerHeader = Annotated[str | None, Header(alias="X-Reviewer")]


def _resolve_actor(header_value: str | None, *fallbacks: str | None) -> str:
    for candidate in (header_value, *fallbacks):
        if candidate and candidate.strip():
            return candidate.strip()
    return "human"


@router.post("/documents/{document_id}/labels/auto", response_model=list[LabelOut])
async def auto_document_labels(document_id: uuid.UUID, session: Session) -> list[LabelOut]:
    document = await session.get(Document, document_id)
    if document is None:
        raise AppError("NOT_FOUND", "document not found", status_code=404)
    labels = await auto_label_document(session, document)
    return [LabelOut.model_validate(label) for label in labels]


@router.post("/documents/{document_id}/labels/qa", response_model=list[LabelOut])
async def generate_document_qa(
    document_id: uuid.UUID,
    session: Session,
    max_chunks: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[LabelOut]:
    """按 chunk 生成 QA 对（target_type=chunk, key=qa_pairs, source=llm, status=pending）。"""
    document = await session.get(Document, document_id)
    if document is None:
        raise AppError("NOT_FOUND", "document not found", status_code=404)
    labels = await generate_chunk_qa(session, document, max_chunks=max_chunks)
    return [LabelOut.model_validate(label) for label in labels]


@router.post("/chunks/{chunk_id}/labels/auto", response_model=list[LabelOut])
async def auto_chunk_labels(chunk_id: uuid.UUID, session: Session) -> list[LabelOut]:
    chunk = await session.get(Chunk, chunk_id)
    if chunk is None:
        raise AppError("NOT_FOUND", "chunk not found", status_code=404)
    labels = await auto_label_chunk(session, chunk)
    return [LabelOut.model_validate(label) for label in labels]


@router.get("/labels/schema", response_model=LabelSchemaOut)
async def get_label_schema() -> LabelSchemaOut:
    return LabelSchemaOut.model_validate(label_schema())


@router.get("/labels/consistency", response_model=LabelConsistencyOut)
async def get_label_consistency(
    session: Session,
    kb_id: Annotated[uuid.UUID | None, Query()] = None,
) -> LabelConsistencyOut:
    """按 target_type/target_id/key 统计 approved/rejected/pending，给出简单一致性摘要。"""
    summary = await label_consistency(session, kb_id)
    return LabelConsistencyOut.model_validate(summary)


@router.get("/labels", response_model=list[LabelOut])
async def list_labels(
    session: Session,
    kb_id: Annotated[uuid.UUID | None, Query()] = None,
    status: Annotated[LabelStatus | None, Query()] = None,
    target_type: Annotated[LabelTargetType | None, Query()] = None,
    target_id: Annotated[uuid.UUID | None, Query()] = None,
    key: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[LabelOut]:
    stmt = select(Label)
    if kb_id is not None:
        stmt = stmt.where(Label.kb_id == kb_id)
    if status is not None:
        stmt = stmt.where(Label.status == status)
    if target_type is not None:
        stmt = stmt.where(Label.target_type == target_type)
    if target_id is not None:
        stmt = stmt.where(Label.target_id == target_id)
    if key is not None:
        stmt = stmt.where(Label.key == key)

    rows = list(
        (
            await session.scalars(
                stmt.order_by(Label.created_at.desc(), Label.key).offset(offset).limit(limit)
            )
        ).all()
    )
    return [LabelOut.model_validate(row) for row in rows]


@router.post("/labels/bulk", response_model=LabelBulkResult)
async def bulk_review_labels(
    payload: LabelBulkRequest,
    session: Session,
    x_reviewer: ReviewerHeader = None,
) -> LabelBulkResult:
    """批量 approve/reject（每条写 LabelHistory）。"""
    actor = _resolve_actor(x_reviewer, payload.reviewer)
    rows = list((await session.scalars(select(Label).where(Label.id.in_(payload.ids)))).all())
    if not rows:
        raise AppError("NOT_FOUND", "no labels found for given ids", status_code=404)

    now = datetime.now(UTC)
    for label in rows:
        old = label_snapshot(label)
        label.status = payload.status
        label.reviewed_by = actor
        label.updated_at = now
        record_label_history(
            session,
            label,
            action="bulk_review",
            actor=actor,
            old_value=old,
            new_value=label_snapshot(label),
        )

    await session.commit()
    clear_retrieval_cache()
    for label in rows:
        await session.refresh(label)
    return LabelBulkResult(
        updated=len(rows),
        status=payload.status,
        labels=[LabelOut.model_validate(label) for label in rows],
    )


@router.patch("/labels/{label_id}", response_model=LabelOut)
async def patch_label(
    label_id: uuid.UUID,
    payload: LabelPatch,
    session: Session,
    x_reviewer: ReviewerHeader = None,
) -> LabelOut:
    label = await session.get(Label, label_id)
    if label is None:
        raise AppError("NOT_FOUND", "label not found", status_code=404)

    fields = payload.model_fields_set
    if "value" in fields:
        old = label_snapshot(label)
        # 人工修改值 → 该标注转人工所有，默认直接通过
        label.value = payload.value
        label.source = "human"
        label.confidence = None
        label.status = payload.status or "approved"
    elif "status" in fields:
        if payload.status is None:
            raise AppError("VALIDATION_ERROR", "status cannot be null", status_code=422)
        old = label_snapshot(label)
        label.status = payload.status
    else:
        raise AppError("VALIDATION_ERROR", "expected status and/or value", status_code=422)

    actor = _resolve_actor(x_reviewer, payload.reviewer)
    label.reviewed_by = actor
    label.updated_at = datetime.now(UTC)
    record_label_history(
        session,
        label,
        action="review",
        actor=actor,
        old_value=old,
        new_value=label_snapshot(label),
    )

    await session.commit()
    clear_retrieval_cache()
    await session.refresh(label)
    return LabelOut.model_validate(label)
