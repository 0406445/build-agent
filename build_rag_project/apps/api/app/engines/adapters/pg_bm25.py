"""Postgres BM25/Trigram 引擎。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.base import Capability, Engine, Health, Hit, IndexStats
from app.engines.registry import register_engine
from app.services.chunking import search_tokens


def _uuid(value: Any) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


@register_engine("pg_bm25")
class PgBm25Engine(Engine):
    capabilities = {Capability.KEYWORD, Capability.HYBRID}

    def __init__(self, session: AsyncSession, **_: Any) -> None:
        self.session = session

    async def index(
        self, kb_id: str, chunks: list[Any], config: dict[str, Any] | None = None
    ) -> IndexStats:
        # 关键词索引就是 chunk.search_tokens 的表达式索引，无需额外写入
        return IndexStats(indexed=len(chunks))

    async def search(
        self,
        kb_id: str,
        query: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
    ) -> list[Hit]:
        tokens = search_tokens(query)
        sql = """
            SELECT id, document_id, content,
                   ts_rank_cd(
                       to_tsvector('simple', search_tokens),
                       plainto_tsquery('simple', :q)
                   ) AS rank,
                   similarity(content, :raw) AS trgm
            FROM chunk
            WHERE kb_id = :kb
        """
        params: dict[str, Any] = {"q": tokens, "raw": query, "kb": kb_id, "k": top_k}
        filters = filters or {}
        document_ids = filters.get("document_ids")
        if document_ids is None and filters.get("document_id"):
            document_ids = [filters["document_id"]]
        if document_ids:
            ids = [item for item in (_uuid(value) for value in document_ids) if item]
            if not ids:
                return []
            sql += " AND document_id = ANY(:docs)"
            params["docs"] = ids
        sql += " ORDER BY rank DESC, trgm DESC LIMIT :k"
        rows = (await self.session.execute(text(sql), params)).all()
        hits = [
            Hit(
                chunk_id=str(row.id),
                document_id=str(row.document_id),
                content=row.content,
                score=float(row.rank or 0) + 0.2 * float(row.trgm or 0),
                metadata={"engine": "pg_bm25", "trgm": float(row.trgm or 0)},
            )
            for row in rows
        ]
        return [h for h in hits if h.score > 0][:top_k]

    async def delete(self, kb_id: str, chunk_ids: list[str]) -> None:
        return None

    async def health(self) -> Health:
        try:
            await self.session.execute(text("SELECT 1"))
            return Health(ok=True)
        except Exception as exc:  # noqa: BLE001
            return Health(ok=False, message=str(exc))
