"""Graph RAG 引擎（R361，CONTRACTS §4 `graph`）。

索引：jieba 分词 → 去停用词 → 每 chunk 取 top N 词项 → chunk ↔ 词项共现图，
落盘 `data/graph/<kb_id>.json`（见 `app.services.graph_index`）；正文仍在 Postgres。

检索（1-hop）：
1. query 分词 → 命中词项节点 → 取相邻 chunk 节点；
2. 打分 = 0.7 × query 词覆盖 + 0.3 × 边权强度（都归一化到 [0,1]）；
3. 图里没有命中（未建图 / 词项全部未命中）→ `LIKE` 关键词粗筛兜底；
4. 命中 chunk_ids 回表取正文，`metadata.matched_terms` 给出实际命中的 query 词。

不引入新依赖，也不需要 embedding。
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
from app.services import graph_index

logger = logging.getLogger(__name__)

MAX_TOP_K = 50


class GraphRagConfig(EngineConfig):
    """graphrag 引擎配置。"""

    max_terms_per_chunk: int = Field(
        default=8, ge=1, le=32, description="每个 chunk 建图时保留的词项数（top TF）"
    )
    min_term_len: int = Field(default=2, ge=1, le=6, description="词项最小长度（过滤单字）")
    max_query_terms: int = Field(default=8, ge=1, le=32, description="query 最多使用的词项数")
    max_candidates: int = Field(default=50, ge=1, le=500, description="回表取正文的候选 chunk 上限")
    like_fallback: bool = Field(default=True, description="图未命中时是否用 LIKE 粗筛兜底")
    data_dir: str | None = Field(default=None, description="图文件目录；空 = <UPLOAD_DIR>/../graph")


def _field(chunk: Any, name: str, default: Any = None) -> Any:
    if isinstance(chunk, dict):
        return chunk.get(name, default)
    return getattr(chunk, name, default)


def _as_uuid(value: Any) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _doc_filter(filters: dict[str, Any] | None) -> set[str]:
    filters = filters or {}
    docs = filters.get("document_ids")
    if docs is None and filters.get("document_id"):
        docs = [filters["document_id"]]
    return {str(item) for item in docs} if docs else set()


@register_engine("graphrag")
class GraphRagEngine(Engine):
    capabilities = {Capability.GRAPH}
    config_model = GraphRagConfig

    def __init__(self, session: AsyncSession | None = None, **_: Any) -> None:
        self.session = session

    # --- 配置 -----------------------------------------------------------
    def _config(self, config: dict[str, Any] | None) -> GraphRagConfig:
        return GraphRagConfig.model_validate(config or {})

    # --- DB 辅助 --------------------------------------------------------
    async def _load_kb_chunks(self, kb_id: str) -> list[dict[str, Any]]:
        if self.session is None:
            return []
        rows = (
            await self.session.execute(
                text(
                    "SELECT id, document_id, ordinal, heading, content FROM chunk WHERE kb_id = :kb"
                ),
                {"kb": kb_id},
            )
        ).all()
        return [
            {
                "id": str(row.id),
                "document_id": str(row.document_id),
                "ordinal": int(row.ordinal or 0),
                "heading": row.heading,
                "content": row.content or "",
            }
            for row in rows
        ]

    async def _fetch(self, chunk_ids: list[str]) -> dict[str, dict[str, Any]]:
        if self.session is None:
            return {}
        ids = [item for item in (_as_uuid(value) for value in chunk_ids) if item]
        if not ids:
            return {}
        rows = (
            await self.session.execute(
                text("SELECT id, document_id, content FROM chunk WHERE id = ANY(:ids)"),
                {"ids": ids},
            )
        ).all()
        return {
            str(row.id): {"document_id": str(row.document_id), "content": row.content or ""}
            for row in rows
        }

    @staticmethod
    def _as_row(chunk: Any) -> dict[str, Any] | None:
        chunk_id = str(_field(chunk, "id") or "")
        document_id = str(_field(chunk, "document_id") or "")
        content = str(_field(chunk, "content") or "")
        if not chunk_id or not document_id or not content.strip():
            return None
        return {
            "id": chunk_id,
            "document_id": document_id,
            "ordinal": int(_field(chunk, "ordinal") or 0),
            "heading": _field(chunk, "heading"),
            "content": content,
        }

    def _merge_rows(self, rows: list[dict[str, Any]], chunks: list[Any]) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {row["id"]: row for row in rows}
        for chunk in chunks:
            row = self._as_row(chunk)
            if row is not None:
                merged[row["id"]] = row
        return list(merged.values())

    # --- Engine 实现 ----------------------------------------------------
    async def index(
        self, kb_id: str, chunks: list[Any], config: dict[str, Any] | None = None
    ) -> IndexStats:
        cfg = self._config(config)
        stats = IndexStats()
        try:
            rows = await self._load_kb_chunks(kb_id)
            items = self._merge_rows(rows, chunks)
            if not items:
                return stats
            graph = graph_index.build_graph(
                kb_id,
                items,
                existing=graph_index.load_graph(kb_id, cfg.data_dir),
                top_terms=cfg.max_terms_per_chunk,
                min_term_len=cfg.min_term_len,
                prune=bool(rows),  # 有 DB 快照时才敢丢弃快照外的 chunk 节点
            )
            graph_index.save_graph(kb_id, graph, cfg.data_dir)
        except Exception:  # noqa: BLE001  建图失败只记错误，不打断切片/其它引擎
            logger.warning("graphrag 建图失败", exc_info=True)
            stats.errors = max(1, len(chunks))
            return stats
        stats.indexed = len(items)
        stats.skipped = max(0, len(chunks) - sum(1 for c in chunks if self._as_row(c)))
        return stats

    async def search(
        self,
        kb_id: str,
        query: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
    ) -> list[Hit]:
        cfg = self._config(config)
        query = (query or "").strip()
        if not query:
            return []
        top_k = max(1, min(int(top_k), MAX_TOP_K))
        terms = graph_index.query_terms(query, limit=cfg.max_query_terms)

        graph = graph_index.load_graph(kb_id, cfg.data_dir)
        if graph is not None and terms:
            candidates, used = graph_index.search_candidates(
                graph, query, max_terms=cfg.max_query_terms
            )
            if candidates:
                hits = await self._hits_from_candidates(
                    candidates[: cfg.max_candidates], used, top_k, filters
                )
                if hits:
                    return hits
            reason = "no_node"
        else:
            reason = "no_graph" if graph is None else "no_terms"

        if not cfg.like_fallback:
            return []
        return await self._like_hits(kb_id, query, terms, top_k, filters, reason)

    async def delete(self, kb_id: str, chunk_ids: list[str]) -> None:
        if not chunk_ids:
            return
        try:
            graph_index.remove_chunks(kb_id, [str(item) for item in chunk_ids])
        except Exception:  # noqa: BLE001  清理失败不影响主流程，检索侧会跳过脏 chunk
            logger.warning("graphrag 删除节点失败", exc_info=True)

    async def health(self) -> Health:
        cfg = self._config(None)
        root = graph_index.data_root(cfg.data_dir)
        try:
            root.mkdir(parents=True, exist_ok=True)
            probe = root / ".health"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            files = sorted(path.name for path in root.glob("*.json"))
            return Health(
                ok=True,
                message=f"{len(files)} graph file(s)",
                details={"root": str(root), "graphs": files[:20]},
            )
        except Exception as exc:  # noqa: BLE001
            return Health(
                ok=False,
                message=f"{type(exc).__name__}: {exc}",
                details={"root": str(root)},
            )

    # --- 命中组装 -------------------------------------------------------
    async def _hits_from_candidates(
        self,
        candidates: list[dict[str, Any]],
        used_terms: list[str],
        top_k: int,
        filters: dict[str, Any] | None,
    ) -> list[Hit]:
        docs = _doc_filter(filters)
        fetched = await self._fetch([item["chunk_id"] for item in candidates])
        if not fetched:
            return []

        hits: list[Hit] = []
        for item in candidates:
            row = fetched.get(item["chunk_id"])
            if row is None:
                continue
            if docs and row["document_id"] not in docs:
                continue
            hits.append(
                Hit(
                    chunk_id=item["chunk_id"],
                    document_id=row["document_id"],
                    content=row["content"],
                    score=float(item["score"]),
                    metadata={
                        "engine": "graphrag",
                        "matched_terms": item["terms"],
                        "query_terms": used_terms,
                    },
                )
            )
            if len(hits) >= top_k:
                break
        return hits

    async def _like_hits(
        self,
        kb_id: str,
        query: str,
        terms: list[str],
        top_k: int,
        filters: dict[str, Any] | None,
        reason: str,
    ) -> list[Hit]:
        """图不可用/未命中时的关键词粗筛（分数压低，避免伪装成强命中）。"""
        if self.session is None:
            return []
        probes = [term for term in (terms or []) if len(term) >= 2][:6]
        if not probes:
            probes = [query] if query else []
        probes = [probe for probe in probes if probe]
        if not probes:
            return []

        params: dict[str, Any] = {f"p{index}": f"%{probe}%" for index, probe in enumerate(probes)}
        clauses = " OR ".join(f"content ILIKE :p{index}" for index in range(len(probes)))
        sql = f"SELECT id, document_id, content FROM chunk WHERE kb_id = :kb AND ({clauses})"
        docs = [item for item in (_as_uuid(value) for value in _doc_filter(filters)) if item]
        if docs:
            sql += " AND document_id = ANY(:docs)"
            params["docs"] = docs
        sql += " LIMIT :k"
        params.update({"kb": kb_id, "k": max(top_k * 3, top_k)})

        rows = (await self.session.execute(text(sql), params)).all()
        hits = [
            Hit(
                chunk_id=str(row.id),
                document_id=str(row.document_id),
                content=row.content or "",
                score=round(max(0.05, 0.5 * _coverage(terms, query, row.content or "")), 4),
                metadata={
                    "engine": "graphrag",
                    "matched_terms": [
                        term for term in (terms or []) if term in (row.content or "").lower()
                    ][:8],
                    "fallback": reason,
                },
            )
            for row in rows
        ]
        hits.sort(key=lambda hit: hit.score, reverse=True)
        return hits[:top_k]


def _coverage(terms: list[str], query: str, content: str) -> float:
    """兜底命中的词面覆盖：优先用 query 词项；没有词项时用整句包含判断。"""
    if not content:
        return 0.0
    haystack = content.lower()
    if terms:
        return sum(1 for term in terms if term in haystack) / len(terms)
    return 1.0 if query and query.lower() in haystack else 0.0
