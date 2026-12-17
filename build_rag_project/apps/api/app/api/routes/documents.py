"""Document / Chunk 路由（R363 版本链 + R365 作业化处理）。"""

from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_session
from app.models import KB, Chunk, Document
from app.schemas.document import (
    ChunkOut,
    ChunkPatch,
    CleanPreview,
    DocumentBatchOut,
    DocumentDetail,
    DocumentOut,
    DocumentPatch,
    DocumentUploadResult,
)
from app.services import jobs as jobs_service
from app.services.archive import extract_zip
from app.services.chunking import search_tokens, token_count
from app.services.index_sync import sync_chunk
from app.services.retrieval import clear_retrieval_cache
from app.services.cleaning import clean_text, diff_preview
from app.services.storage import save_upload
from app.services.versioning import chain_documents, latest_by_filename

router = APIRouter(tags=["documents"])
Session = Annotated[AsyncSession, Depends(get_session)]


def _version_brief(document: Document) -> dict[str, Any]:
    """版本列表条目（DocumentOut 里没有版本字段，这里单独给前端用）。"""
    return {
        "id": str(document.id),
        "kb_id": str(document.kb_id),
        "filename": document.filename,
        "version": document.version,
        "is_latest": document.is_latest,
        "parent_id": str(document.parent_id) if document.parent_id else None,
        "content_hash": document.content_hash,
        "status": document.status,
        "size": document.size,
        "sha256": document.sha256,
        "error": document.error,
        "created_at": document.created_at.isoformat() if document.created_at else None,
        "processed_at": document.processed_at.isoformat() if document.processed_at else None,
    }


async def _ingest_document(
    session: AsyncSession,
    kb_id: uuid.UUID,
    filename: str,
    path: Path,
    size: int,
    sha: str,
    mime: str,
) -> tuple[Document | None, str, str | None, dict[str, Any]]:
    """把一个已落盘文件登记为文档；返回 (document, status, error, detail)。"""
    # 去重：同 KB 同文件名同 sha256 且仍是最新版 → duplicate（真正的重复上传）
    duplicate = await session.scalar(
        select(Document)
        .where(
            Document.kb_id == kb_id,
            Document.filename == filename,
            Document.sha256 == sha,
            Document.is_latest.is_(True),
        )
        .order_by(Document.created_at.desc())
        .limit(1)
    )
    if duplicate is not None:
        path.unlink(missing_ok=True)
        return None, "duplicate", "duplicate document", {"document_id": str(duplicate.id)}

    # 版本链：同文件名已有版本 → version+1；改名但内容一致 → 也算原文档的新版本
    previous = await latest_by_filename(session, kb_id, filename)
    if previous is None:
        previous = await session.scalar(
            select(Document)
            .where(
                Document.kb_id == kb_id,
                Document.sha256 == sha,
                Document.is_latest.is_(True),
            )
            .order_by(Document.created_at.desc())
            .limit(1)
        )
    version = 1
    parent_id: uuid.UUID | None = None
    if previous is not None:
        version = (previous.version or 1) + 1
        parent_id = previous.id
        previous.is_latest = False

    document = Document(
        kb_id=kb_id,
        filename=filename,
        mime=mime,
        size=size,
        sha256=sha,
        storage_path=str(path),
        version=version,
        parent_id=parent_id,
        is_latest=True,
    )
    session.add(document)
    await session.commit()
    await session.refresh(document)
    return document, "created", None, {}


@router.post("/kbs/{kb_id}/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    kb_id: uuid.UUID, session: Session, file: UploadFile = File(...)
) -> DocumentOut:
    if await session.get(KB, kb_id) is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)

    filename = file.filename or "upload"
    if Path(filename).suffix.lower() == ".zip":
        raise AppError(
            "VALIDATION_ERROR",
            "zip 请使用 /kbs/:id/documents/batch（支持解压/批量）",
            status_code=400,
        )

    path, size, sha, mime = save_upload(str(kb_id), file)
    document, _status, error, detail = await _ingest_document(
        session, kb_id, filename, path, size, sha, mime
    )
    if document is None:
        raise AppError(
            "CONFLICT",
            error or "duplicate document",
            status_code=409,
            details=detail,
        )
    return DocumentOut.model_validate(document)


@router.post("/kbs/{kb_id}/documents/batch", response_model=DocumentBatchOut, status_code=201)
async def upload_documents_batch(
    kb_id: uuid.UUID,
    session: Session,
    files: Annotated[list[UploadFile], File(...)],
) -> DocumentBatchOut:
    """批量上传：支持多文件/文件夹；`.zip` 自动解压后逐个登记。

    单文件大小受 `MAX_UPLOAD_MB` 限制（默认 1GB，含 zip 包本身）；
    文件夹/批次总量不截断，但 zip 解压有总大小与条目数保护。
    """
    if await session.get(KB, kb_id) is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    settings = get_settings()
    if len(files) > settings.max_batch_files:
        raise AppError(
            "VALIDATION_ERROR",
            f"too many files in one batch (>{settings.max_batch_files})",
            status_code=400,
        )

    documents: list[Document] = []
    results: list[DocumentUploadResult] = []
    duplicates = 0
    failed = 0

    for upload in files:
        filename = upload.filename or "upload"
        suffix = Path(filename).suffix.lower()
        path: Path | None = None
        try:
            path, size, sha, mime = save_upload(str(kb_id), upload)
            if suffix != ".zip":
                document, _status, error, detail = await _ingest_document(
                    session, kb_id, filename, path, size, sha, mime
                )
                if document is not None:
                    documents.append(document)
                    results.append(
                        DocumentUploadResult(
                            filename=filename, status="created", document_id=document.id
                        )
                    )
                else:
                    duplicates += 1
                    results.append(
                        DocumentUploadResult(
                            filename=filename,
                            status="duplicate",
                            document_id=uuid.UUID(detail["document_id"])
                            if detail.get("document_id")
                            else None,
                            error=error,
                        )
                    )
                continue

            # zip：解压后逐个登记；压缩包本身不保留
            try:
                extracted, errors = extract_zip(path, str(kb_id))
            finally:
                path.unlink(missing_ok=True)
            for item in errors:
                failed += 1
                results.append(
                    DocumentUploadResult(
                        filename=item["filename"], status="failed", error=item["error"]
                    )
                )
            for item in extracted:
                try:
                    document, _status, error, detail = await _ingest_document(
                        session,
                        kb_id,
                        item.filename,
                        item.path,
                        item.size,
                        item.sha256,
                        mimetypes.guess_type(item.filename)[0] or "application/octet-stream",
                    )
                except Exception as exc:  # noqa: BLE001
                    await session.rollback()
                    item.path.unlink(missing_ok=True)
                    failed += 1
                    results.append(
                        DocumentUploadResult(
                            filename=item.filename,
                            status="failed",
                            error=f"{type(exc).__name__}: {exc}",
                        )
                    )
                    continue
                if document is not None:
                    documents.append(document)
                    results.append(
                        DocumentUploadResult(
                            filename=item.filename,
                            status="created",
                            document_id=document.id,
                        )
                    )
                else:
                    duplicates += 1
                    results.append(
                        DocumentUploadResult(
                            filename=item.filename,
                            status="duplicate",
                            document_id=uuid.UUID(detail["document_id"])
                            if detail.get("document_id")
                            else None,
                            error=error,
                        )
                    )
        except AppError as exc:
            failed += 1
            if path is not None:
                path.unlink(missing_ok=True)
            results.append(
                DocumentUploadResult(filename=filename, status="failed", error=exc.message)
            )
        except Exception as exc:  # noqa: BLE001
            failed += 1
            results.append(
                DocumentUploadResult(
                    filename=filename, status="failed", error=f"{type(exc).__name__}: {exc}"
                )
            )
            if path is not None:
                path.unlink(missing_ok=True)

    return DocumentBatchOut(
        files=len(files),
        created=len(documents),
        duplicates=duplicates,
        failed=failed,
        documents=[DocumentOut.model_validate(item) for item in documents],
        results=results,
    )


@router.get("/kbs/{kb_id}/documents", response_model=list[DocumentOut])
async def list_documents(kb_id: uuid.UUID, session: Session) -> list[DocumentOut]:
    rows = list(
        (
            await session.scalars(
                select(Document)
                .where(Document.kb_id == kb_id)
                .order_by(Document.created_at.desc())
            )
        ).all()
    )
    return [DocumentOut.model_validate(row) for row in rows]


@router.get("/documents/{document_id}", response_model=DocumentDetail)
async def get_document(document_id: uuid.UUID, session: Session) -> DocumentDetail:
    document = await session.get(Document, document_id)
    if document is None:
        raise AppError("NOT_FOUND", "document not found", status_code=404)
    return DocumentDetail.model_validate(document)


@router.patch("/documents/{document_id}", response_model=DocumentOut)
async def patch_document(
    document_id: uuid.UUID, payload: DocumentPatch, session: Session
) -> DocumentOut:
    document = await session.get(Document, document_id)
    if document is None:
        raise AppError("NOT_FOUND", "document not found", status_code=404)
    if payload.meta is not None:
        document.meta = {**(document.meta or {}), **payload.meta}
    await session.commit()
    clear_retrieval_cache()
    await session.refresh(document)
    return DocumentOut.model_validate(document)


@router.get("/documents/{document_id}/versions")
async def list_versions(document_id: uuid.UUID, session: Session) -> list[dict[str, Any]]:
    """同一条版本链上的所有版本（按 version desc）。"""
    document = await session.get(Document, document_id)
    if document is None:
        raise AppError("NOT_FOUND", "document not found", status_code=404)
    chain = await chain_documents(session, document)
    return [_version_brief(item) for item in chain]


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: uuid.UUID, session: Session) -> None:
    document = await session.get(Document, document_id)
    if document is None:
        raise AppError("NOT_FOUND", "document not found", status_code=404)
    # 删除最新版时把上一版标回 latest，保持链上只有一个最新
    parent = None
    if document.is_latest and document.parent_id is not None:
        parent = await session.get(Document, document.parent_id)
    await session.delete(document)
    if parent is not None:
        parent.is_latest = True
    await session.commit()
    clear_retrieval_cache()


@router.post("/documents/{document_id}/process", status_code=202)
async def process(document_id: uuid.UUID, session: Session) -> dict[str, Any]:
    """创建（或复用）process_document 作业；后台 worker 执行流水线。"""
    document = await session.get(Document, document_id)
    if document is None:
        raise AppError("NOT_FOUND", "document not found", status_code=404)

    existing = await jobs_service.active_job_for(
        session, jobs_service.JOB_PROCESS_DOCUMENT, document.id
    )
    if existing is None:
        # 只有新建作业时才重置状态，幂等返回时不打扰正在跑的流水线
        document.status = "uploaded"
        document.error = None
    job, created = await jobs_service.enqueue_process_document(session, document)
    return {
        "status": "accepted",
        "job_id": str(job.id),
        "document_id": str(document.id),
        "job_status": job.status,
        "reused": not created,
    }


@router.get("/documents/{document_id}/chunks", response_model=list[ChunkOut])
async def list_chunks(document_id: uuid.UUID, session: Session) -> list[ChunkOut]:
    rows = list(
        (
            await session.scalars(
                select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.ordinal)
            )
        ).all()
    )
    return [ChunkOut.model_validate(row) for row in rows]


@router.patch("/chunks/{chunk_id}", response_model=ChunkOut)
async def patch_chunk(chunk_id: uuid.UUID, payload: ChunkPatch, session: Session) -> ChunkOut:
    chunk = await session.get(Chunk, chunk_id)
    if chunk is None:
        raise AppError("NOT_FOUND", "chunk not found", status_code=404)
    content_changed = payload.content is not None
    if content_changed:
        chunk.content = payload.content or ""
        chunk.tokens = token_count(chunk.content)
        chunk.search_tokens = search_tokens(chunk.content)
        # 内容变了旧向量失效；sync_chunk 会重算并同步外部引擎
        chunk.embedding = None
    if payload.meta is not None:
        chunk.meta = payload.meta
    await sync_chunk(session, chunk, refresh_embedding=content_changed)
    await session.commit()
    clear_retrieval_cache()
    await session.refresh(chunk)
    return ChunkOut.model_validate(chunk)


@router.delete("/chunks/{chunk_id}", status_code=204)
async def delete_chunk(chunk_id: uuid.UUID, session: Session) -> None:
    chunk = await session.get(Chunk, chunk_id)
    if chunk is None:
        raise AppError("NOT_FOUND", "chunk not found", status_code=404)
    await sync_chunk(session, chunk, deleted=True)
    await session.delete(chunk)
    await session.commit()
    clear_retrieval_cache()


@router.get("/documents/{document_id}/clean-preview", response_model=CleanPreview)
async def clean_preview(document_id: uuid.UUID, session: Session) -> CleanPreview:
    document = await session.get(Document, document_id)
    if document is None:
        raise AppError("NOT_FOUND", "document not found", status_code=404)
    raw = document.raw_text or ""
    cleaned, stats = clean_text(raw)
    return CleanPreview(
        document_id=document.id,
        raw_chars=stats["raw_chars"],
        cleaned_chars=stats["cleaned_chars"],
        removed_lines=stats["removed_lines"],
        diff=diff_preview(raw, cleaned),
    )
