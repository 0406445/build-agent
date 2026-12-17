"""文档处理流水线：解析 → 清洗 → 切片 → 索引（R363 版本 / 增量感知）。"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.engines.base import Capability
from app.models import Chunk, Document, EngineConfig
from app.services.chunking import chunk_text_with_parents, search_tokens, token_count
from app.services.cleaning import clean_text
from app.services.parsing import parse_file
from app.services.versioning import (
    chunk_ids_of,
    content_hash,
    previous_by_filename,
    superseded_documents,
)
from app.services.retrieval import clear_retrieval_cache
from app.services.webhooks import EVENT_DOCUMENT_READY, emit

logger = logging.getLogger(__name__)

# 与 CONTRACTS §3 的 document.status 一致；jobs 会把这些阶段写进 job.progress
STATUS_PARSING = "parsing"
STATUS_PARSED = "parsed"
STATUS_CLEANING = "cleaning"
STATUS_CHUNKED = "chunked"
STATUS_INDEXING = "indexing"
STATUS_READY = "ready"
STATUS_FAILED = "failed"


class ProcessCancelled(Exception):
    """作业被取消；在阶段之间抛出，由 jobs 置 job=cancelled。"""


class ProgressSink(Protocol):
    """阶段进度 / 取消检查回调（jobs.py 实现；不传则无操作）。"""

    async def stage(
        self, status: str, *, stage: str, extra: dict[str, Any] | None = None
    ) -> None: ...

    async def checkpoint(self) -> None: ...


class _NullSink:
    async def stage(
        self, status: str, *, stage: str, extra: dict[str, Any] | None = None
    ) -> None:
        return None

    async def checkpoint(self) -> None:
        return None


async def _enabled_configs(session: Any, kb_id: uuid.UUID) -> list[EngineConfig]:
    return list(
        (
            await session.scalars(
                select(EngineConfig).where(
                    EngineConfig.kb_id == kb_id, EngineConfig.enabled.is_(True)
                )
            )
        ).all()
    )


async def process_document(
    document_id: uuid.UUID, *, reporter: ProgressSink | None = None
) -> dict[str, Any]:
    """跑完整流水线。

    成功返回结果摘要；失败先落库 `status=failed` 再把异常抛给调用方（job 决定是否重试）；
    取消抛 `ProcessCancelled`。
    """
    sink: ProgressSink = reporter or _NullSink()

    async with SessionLocal() as session:
        document = await session.get(Document, document_id)
        if document is None:
            raise ProcessCancelled(f"document {document_id} not found")

        kb_id = document.kb_id
        try:
            # 1. 解析 -------------------------------------------------------
            document.status = STATUS_PARSING
            document.error = None
            await session.commit()
            await sink.stage(STATUS_PARSING, stage="parse", extra={"percent": 10})
            await sink.checkpoint()

            raw_text, meta = parse_file(Path(document.storage_path))
            document.raw_text = raw_text
            document.meta = {**(document.meta or {}), **meta}
            document.status = STATUS_PARSED
            await session.commit()
            await sink.stage(STATUS_PARSED, stage="parse", extra={"percent": 20})
            await sink.checkpoint()

            # 2. 清洗 -------------------------------------------------------
            document.status = STATUS_CLEANING
            await session.commit()
            await sink.stage(STATUS_CLEANING, stage="clean", extra={"percent": 30})

            cleaned, stats = clean_text(raw_text)
            document.cleaned_text = cleaned
            document.content_hash = content_hash(cleaned)
            document.meta = {**(document.meta or {}), "clean": stats}
            document.status = STATUS_CHUNKED
            await session.commit()
            await sink.stage(
                STATUS_CHUNKED,
                stage="clean",
                extra={"percent": 35, "content_hash": document.content_hash},
            )
            await sink.checkpoint()

            # 3. 切片（版本感知：同内容复制上一版 chunk，否则重建并复用 embedding）--
            previous = await previous_by_filename(session, document)
            prev_chunks: list[Chunk] = []
            if previous is not None:
                prev_chunks = list(
                    (
                        await session.scalars(
                            select(Chunk)
                            .where(Chunk.document_id == previous.id)
                            .order_by(Chunk.ordinal)
                        )
                    ).all()
                )

            same_content = (
                previous is not None
                and previous.content_hash is not None
                and previous.content_hash == document.content_hash
                and len(prev_chunks) > 0
            )

            # 本版本自己的旧 chunk 先删（重跑同一版本时）
            await session.execute(delete(Chunk).where(Chunk.document_id == document.id))

            reused = False
            if same_content:
                rows = [
                    Chunk(
                        kb_id=kb_id,
                        document_id=document.id,
                        ordinal=prev.ordinal,
                        content=prev.content,
                        heading=prev.heading,
                        tokens=prev.tokens,
                        search_tokens=prev.search_tokens,
                        embedding=prev.embedding,
                        meta={**(prev.meta or {}), "reused_from_chunk": str(prev.id)},
                    )
                    for prev in prev_chunks
                ]
                reused = True
            else:
                embedding_cache = {
                    prev.content: prev.embedding
                    for prev in prev_chunks
                    if prev.embedding is not None
                }
                rows = []
                for ordinal, item in enumerate(chunk_text_with_parents(cleaned)):
                    text = str(item["content"])
                    meta: dict[str, Any] = {}
                    if isinstance(item.get("parent"), dict):
                        meta["parent"] = item["parent"]
                    rows.append(
                        Chunk(
                            kb_id=kb_id,
                            document_id=document.id,
                            ordinal=ordinal,
                            content=text,
                            heading=item.get("heading"),
                            tokens=token_count(text),
                            search_tokens=search_tokens(text),
                            embedding=embedding_cache.get(text),
                            meta=meta,
                        )
                    )
            session.add_all(rows)
            document.meta = {
                **(document.meta or {}),
                "version": {
                    "version": document.version,
                    "parent_id": str(previous.id) if previous is not None else None,
                    "reused_previous_chunks": reused,
                },
            }
            document.status = STATUS_INDEXING
            await session.commit()
            await sink.stage(
                STATUS_INDEXING,
                stage="chunk",
                extra={"percent": 55, "chunks": len(rows), "reused_chunks": reused},
            )
            await sink.checkpoint()

            # 4. 索引 -------------------------------------------------------
            configs = await _enabled_configs(session, kb_id)
            indexed: dict[str, Any] = {}
            for config in configs:
                try:
                    from app.engines import get_engine

                    engine = get_engine(config.engine, session=session)
                    capabilities = set(getattr(engine, "capabilities", set()))
                    payload_rows: list[Chunk] = rows
                    if Capability.VECTOR in capabilities:
                        # 已带 embedding 的 chunk（复用上一版）无需重算
                        payload_rows = [row for row in rows if row.embedding is None]
                        if not payload_rows:
                            indexed[config.engine] = {"indexed": 0, "skipped": len(rows)}
                            continue
                    stats_index = await engine.index(str(kb_id), payload_rows, config.config)
                    indexed[config.engine] = {
                        "indexed": stats_index.indexed,
                        "skipped": stats_index.skipped,
                        "errors": stats_index.errors,
                    }
                except Exception as exc:
                    indexed[config.engine] = {"error": f"{type(exc).__name__}: {exc}"}
                    continue

            await sink.checkpoint()

            # 5. 清理旧版本 chunk / 索引 -------------------------------------
            old_docs = await superseded_documents(session, document)
            removed_chunks = 0
            if old_docs:
                old_ids = await chunk_ids_of(session, [item.id for item in old_docs])
                removed_chunks = len(old_ids)
                if old_ids:
                    from app.engines import get_engine

                    for config in configs:
                        try:
                            engine = get_engine(config.engine, session=session)
                            await engine.delete(str(kb_id), [str(item) for item in old_ids])
                        except Exception:
                            continue
                    await session.execute(delete(Chunk).where(Chunk.id.in_(old_ids)))
            for item in old_docs:
                item.is_latest = False

            document.status = STATUS_READY
            document.processed_at = datetime.now(timezone.utc)
            await session.commit()
            clear_retrieval_cache()
            await sink.stage(STATUS_READY, stage="index", extra={"percent": 100})

            # R368：ready 后发出站 webhook（未配置 URL 时 emit 直接返回；失败只 log）
            try:
                await emit(
                    EVENT_DOCUMENT_READY,
                    {
                        "kb_id": str(kb_id),
                        "document_id": str(document.id),
                        "filename": document.filename,
                        "version": document.version,
                        "chunks": len(rows),
                    },
                )
            except Exception:
                logger.warning("document.ready webhook failed", exc_info=True)

            return {
                "document_id": str(document.id),
                "status": STATUS_READY,
                "version": document.version,
                "content_hash": document.content_hash,
                "chunks": len(rows),
                "reused_chunks": reused,
                "previous_document_id": str(previous.id) if previous is not None else None,
                "removed_previous_chunks": removed_chunks,
                "engines": indexed,
            }
        except ProcessCancelled:
            await session.rollback()
            raise
        except Exception as exc:
            await session.rollback()
            document = await session.get(Document, document_id)
            if document is not None:
                document.status = STATUS_FAILED
                document.error = f"{type(exc).__name__}: {exc}"
                await session.commit()
            raise
