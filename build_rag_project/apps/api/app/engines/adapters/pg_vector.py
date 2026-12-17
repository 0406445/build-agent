"""pgvector 向量引擎（CONTRACTS §4）。

chunk.embedding 已由 models 定义为 `vector(512)` 并有 hnsw 余弦索引，
本适配器只负责把 chunk 文本批量向量化后回写，并用 `<=>` 做余弦检索。
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from pydantic import Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.base import Capability, Engine, EngineConfig, Health, Hit, IndexStats
from app.engines.registry import register_engine
from app.services.embedding import embed_query, embed_texts

logger = logging.getLogger(__name__)


class PgVectorConfig(EngineConfig):
    """向量引擎配置。"""

    batch_size: int = Field(default=32, ge=1, le=256, description="批量 embedding 的条数")


def _field(chunk: Any, name: str, default: Any = None) -> Any:
    """兼容 ORM 对象与 dict 形式的 chunk。"""
    if isinstance(chunk, dict):
        return chunk.get(name, default)
    return getattr(chunk, name, default)


def _vector_literal(vector: list[float]) -> str:
    """转成 pgvector 可解析的字面量，避免依赖 asyncpg 的类型注册。"""
    return "[" + ",".join(f"{value:.8f}" for value in vector) + "]"


def _uuid(value: Any) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


@register_engine("pg_vector")
class PgVectorEngine(Engine):
    capabilities = {Capability.VECTOR, Capability.HYBRID}
    config_model = PgVectorConfig

    def __init__(self, session: AsyncSession, **_: Any) -> None:
        self.session = session

    def _config(self, config: dict[str, Any] | None) -> PgVectorConfig:
        return PgVectorConfig.model_validate(config or {})

    async def index(
        self, kb_id: str, chunks: list[Any], config: dict[str, Any] | None = None
    ) -> IndexStats:
        cfg = self._config(config)
        stats = IndexStats()
        items = [
            chunk
            for chunk in chunks
            if _field(chunk, "id") is not None and (_field(chunk, "content") or "").strip()
        ]
        stats.skipped = len(chunks) - len(items)
        if not items:
            return stats

        # 流水线里 chunk 可能尚未落库；先 flush，UPDATE 才能命中行
        await self.session.flush()

        for start in range(0, len(items), cfg.batch_size):
            batch = items[start : start + cfg.batch_size]
            try:
                vectors = await embed_texts([str(_field(item, "content")) for item in batch])
            except Exception:  # noqa: BLE001  失败计入错误，不中断整批
                stats.errors += len(batch)
                continue

            rows: list[dict[str, Any]] = []
            for item, vector in zip(batch, vectors, strict=True):
                chunk_id = _uuid(_field(item, "id"))
                if chunk_id is None:
                    stats.errors += 1
                    continue
                rows.append({"id": chunk_id, "v": _vector_literal(vector)})

            if not rows:
                continue
            try:
                await self.session.execute(
                    text("UPDATE chunk SET embedding = CAST(:v AS vector) WHERE id = :id"),
                    rows,
                )
            except Exception:  # 不 rollback，避免打断调用方的事务
                logger.warning("pg_vector 写入失败（%d 条）", len(rows), exc_info=True)
                stats.errors += len(rows)
                continue
            stats.indexed += len(rows)

        await self.session.flush()
        return stats

    async def search(
        self,
        kb_id: str,
        query: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
    ) -> list[Hit]:
        if not query.strip():
            return []
        kb = _uuid(kb_id)
        if kb is None:
            return []

        vector = await embed_query(query)
        sql = """
            SELECT id, document_id, content,
                   1 - (embedding <=> CAST(:vec AS vector)) AS score
            FROM chunk
            WHERE kb_id = :kb AND embedding IS NOT NULL
        """
        params: dict[str, Any] = {
            "vec": _vector_literal(vector),
            "kb": kb,
            "k": max(1, min(int(top_k), 200)),
        }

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

        sql += " ORDER BY embedding <=> CAST(:vec AS vector) LIMIT :k"

        rows = (await self.session.execute(text(sql), params)).all()
        hits = [
            Hit(
                chunk_id=str(row.id),
                document_id=str(row.document_id),
                content=row.content,
                score=float(row.score or 0.0),
                metadata={"engine": "pg_vector"},
            )
            for row in rows
        ]
        return [hit for hit in hits if hit.score > 0][: int(top_k)]

    async def delete(self, kb_id: str, chunk_ids: list[str]) -> None:
        ids = [item for item in (_uuid(value) for value in chunk_ids) if item]
        if not ids:
            return
        # 只清空向量，保留 chunk 数据
        await self.session.execute(
            text("UPDATE chunk SET embedding = NULL WHERE id = ANY(:ids)"), {"ids": ids}
        )

    async def health(self) -> Health:
        try:
            await self.session.execute(text("SELECT 1"))
            return Health(ok=True, details={"engine": "pg_vector"})
        except Exception as exc:  # noqa: BLE001
            return Health(ok=False, message=str(exc))
