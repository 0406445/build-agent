"""SAG2 关键词引擎：SQLite FTS5 + BM25 + JEV 证据判定（CONTRACTS §4）。

每个知识库一个独立 SQLite 文件：`{path}/{kb_id}.db`。

表结构：

- `chunks(chunk_id TEXT PRIMARY KEY, document_id TEXT, content TEXT, metadata TEXT)`
- `chunks_fts(chunk_id UNINDEXED, document_id UNINDEXED, content)`，FTS5；
  写入的是 jieba `cut_for_search` 后的空格文本，配合 unicode61 让中文可检索。

检索流程：

1. FTS5 `MATCH` + `bm25(chunks_fts)` 取最多 100 个候选（bm25 越小越相关，取负转为正分）；
2. 配置了 `SAG2_JEV_URL / SAG2_JEV_KEY / SAG2_JEV_MODEL` 且 `use_jev` 为真时，
   把候选 POST 给 JEV 服务做相关性判定；
3. JEV 未配置或调用失败时本地重排：查询词项覆盖 + 归一化 BM25。

import 阶段不建库、不联网；SQLite 只在方法内打开。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

import httpx
from pydantic import Field

from app.engines.base import Capability, Engine, EngineConfig, Health, Hit, IndexStats
from app.engines.registry import register_engine
from app.services.chunking import search_tokens

logger = logging.getLogger(__name__)

DEFAULT_PATH = "./data/sag2"
CANDIDATE_LIMIT = 100
_LOCAL_BM25_WEIGHT = 0.4
_LOCAL_COVERAGE_WEIGHT = 0.6
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
_TOKEN_SAFE = re.compile(r"[^0-9A-Za-z_\u4e00-\u9fff]+")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY,
    document_id TEXT,
    content TEXT,
    metadata TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id UNINDEXED,
    document_id UNINDEXED,
    content,
    tokenize = 'unicode61'
);
CREATE INDEX IF NOT EXISTS ix_chunks_document ON chunks(document_id);
"""


class Sag2Config(EngineConfig):
    """SAG2 配置；`path` 是 SQLite 目录，可用 `SAG2_PATH` 兜底。"""

    path: str = Field(default=DEFAULT_PATH, description="SQLite 数据库目录")
    top_k: int = Field(default=10, ge=1, le=100, description="默认返回条数")
    use_jev: bool = Field(default=True, description="有 JEV 配置时是否做证据判定")


def _field(chunk: Any, name: str, default: Any = None) -> Any:
    """兼容 ORM 对象与 dict 形式的 chunk。"""
    if isinstance(chunk, dict):
        return chunk.get(name, default)
    return getattr(chunk, name, default)


def _chunk_metadata(chunk: Any) -> dict[str, Any]:
    # ORM 的 metadata 列映射在 `meta` 属性上；Base.metadata 是 MetaData，需排除
    value = _field(chunk, "meta")
    if not isinstance(value, dict):
        value = _field(chunk, "metadata")
    return value if isinstance(value, dict) else {}


def _safe_kb_id(kb_id: Any) -> str:
    name = _SAFE_NAME.sub("_", str(kb_id).strip())
    return name.strip("._") or "kb"


def _tokens(text: str) -> list[str]:
    raw = search_tokens(text or "").split()
    seen: set[str] = set()
    result: list[str] = []
    for token in raw:
        token = _TOKEN_SAFE.sub("", token)
        if not token or token in seen:
            continue
        seen.add(token)
        result.append(token)
    return result


def _match_query(query: str) -> str:
    tokens = _tokens(query)
    return " OR ".join(f'"{token}"' for token in tokens)


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


@register_engine("sag2")
class Sag2Engine(Engine):
    capabilities = {Capability.KEYWORD, Capability.HYBRID}
    config_model = Sag2Config

    def __init__(self, session: Any = None, **_: Any) -> None:
        # session 仅为与 pg_* 引擎统一注入方式，本引擎不依赖 PG
        self.session = session

    # --- 配置 / 路径 ----------------------------------------------------
    def _config(self, config: dict[str, Any] | None) -> Sag2Config:
        merged: dict[str, Any] = {"path": os.environ.get("SAG2_PATH") or DEFAULT_PATH}
        for key, value in (config or {}).items():
            if key in Sag2Config.model_fields and value not in (None, ""):
                merged[key] = value
        return Sag2Config.model_validate(merged)

    def _db_path(self, kb_id: str, config: Sag2Config) -> Path:
        return Path(config.path).expanduser() / f"{_safe_kb_id(kb_id)}.db"

    @staticmethod
    def _connect(path: Path, *, create: bool) -> sqlite3.Connection:
        if not create:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(path), timeout=10.0)
            conn.execute("PRAGMA journal_mode=WAL")
        conn.row_factory = sqlite3.Row
        return conn

    # --- Engine 实现 ----------------------------------------------------
    async def index(
        self, kb_id: str, chunks: list[Any], config: dict[str, Any] | None = None
    ) -> IndexStats:
        cfg = self._config(config)
        items: list[dict[str, Any]] = []
        errors = 0
        for chunk in chunks:
            chunk_id = _field(chunk, "id")
            content = str(_field(chunk, "content") or "")
            if chunk_id is None or not content.strip():
                errors += 1
                continue
            items.append(
                {
                    "chunk_id": str(chunk_id),
                    "document_id": str(_field(chunk, "document_id") or ""),
                    "content": content,
                    "metadata": json.dumps(_chunk_metadata(chunk), ensure_ascii=False, default=str),
                }
            )
        if not items:
            return IndexStats(indexed=0, skipped=len(chunks) - errors, errors=errors)

        path = self._db_path(kb_id, cfg)
        try:
            indexed = await asyncio.to_thread(self._index_sync, path, items)
        except Exception:  # noqa: BLE001  SQLite 不可写时降级，由 health 暴露
            logger.warning("sag2 索引失败：%s", path, exc_info=True)
            return IndexStats(indexed=0, skipped=0, errors=errors + len(items))
        return IndexStats(indexed=indexed, skipped=len(chunks) - indexed - errors, errors=errors)

    def _index_sync(self, path: Path, items: list[dict[str, Any]]) -> int:
        conn = self._connect(path, create=True)
        try:
            conn.executescript(_SCHEMA)
            with conn:
                for item in items:
                    conn.execute(
                        "INSERT OR REPLACE INTO chunks(chunk_id, document_id, content, metadata)"
                        " VALUES (?, ?, ?, ?)",
                        (
                            item["chunk_id"],
                            item["document_id"],
                            item["content"],
                            item["metadata"],
                        ),
                    )
                    # 先删后插：FTS5 是独立表，不会随 chunks 的 REPLACE 自动更新
                    conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (item["chunk_id"],))
                    conn.execute(
                        "INSERT INTO chunks_fts(chunk_id, document_id, content) VALUES (?, ?, ?)",
                        (
                            item["chunk_id"],
                            item["document_id"],
                            " ".join(_tokens(item["content"])),
                        ),
                    )
            # 把 WAL 折回主库，只读连接（search）不依赖 -wal/-shm
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            return len(items)
        finally:
            conn.close()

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
        cfg = self._config(config)
        limit = max(1, min(int(top_k or cfg.top_k), CANDIDATE_LIMIT))
        path = self._db_path(kb_id, cfg)
        if not path.exists():
            return []

        try:
            candidates = await asyncio.to_thread(self._candidates_sync, path, query, filters)
        except Exception:  # noqa: BLE001
            logger.warning("sag2 检索失败：%s", path, exc_info=True)
            return []
        if not candidates:
            return []

        local = self._local_scores(query, candidates)
        scored = local
        rerank = "local"
        if cfg.use_jev and self._jev_configured():
            judged = await self._jev_scores(query, local)
            if judged is not None:
                scored = judged
                rerank = "jev"

        scored.sort(key=lambda item: item["score"], reverse=True)
        hits: list[Hit] = []
        for item in scored[:limit]:
            if item["score"] <= 0:
                continue
            metadata: dict[str, Any] = dict(item.get("metadata") or {})
            metadata |= {
                "engine": "sag2",
                "bm25": round(float(item["bm25"]), 6),
                "rerank": rerank,
                "coverage": round(float(item.get("coverage", 0.0)), 6),
            }
            if "jev" in item:
                metadata["jev"] = round(float(item["jev"]), 6)
            hits.append(
                Hit(
                    chunk_id=item["chunk_id"],
                    document_id=item["document_id"],
                    content=item["content"],
                    score=_clamp(item["score"]),
                    metadata=metadata,
                )
            )
        return hits

    def _candidates_sync(
        self, path: Path, query: str, filters: dict[str, Any] | None
    ) -> list[dict[str, Any]]:
        match = _match_query(query)
        if not match:
            return []
        sql = (
            "SELECT f.chunk_id AS chunk_id, f.document_id AS document_id,"
            "       c.content AS content, c.metadata AS metadata,"
            "       bm25(chunks_fts) AS bm25"
            " FROM chunks_fts f"
            " JOIN chunks c ON c.chunk_id = f.chunk_id"
            " WHERE chunks_fts MATCH ?"
        )
        params: list[Any] = [match]

        filters = filters or {}
        document_ids = filters.get("document_ids")
        if document_ids is None and filters.get("document_id"):
            document_ids = [filters["document_id"]]
        if document_ids:
            ids = [str(item) for item in document_ids]
            sql += f" AND f.document_id IN ({','.join('?' for _ in ids)})"
            params.extend(ids)

        sql += " ORDER BY bm25 LIMIT ?"
        params.append(CANDIDATE_LIMIT)

        conn = self._connect(path, create=False)
        try:
            rows = conn.execute(sql, params).fetchall()
        finally:
            conn.close()

        candidates: list[dict[str, Any]] = []
        for row in rows:
            metadata: dict[str, Any] = {}
            try:
                loaded = json.loads(row["metadata"] or "{}")
                if isinstance(loaded, dict):
                    metadata = loaded
            except (TypeError, ValueError):
                metadata = {}
            candidates.append(
                {
                    "chunk_id": str(row["chunk_id"]),
                    "document_id": str(row["document_id"] or ""),
                    "content": str(row["content"] or ""),
                    "metadata": metadata,
                    # SQLite bm25 为负值，越负越相关
                    "bm25": -float(row["bm25"] or 0.0),
                }
            )
        return candidates

    @staticmethod
    def _local_scores(query: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        terms = set(_tokens(query))
        max_bm25 = max((item["bm25"] for item in candidates), default=0.0)
        scored: list[dict[str, Any]] = []
        for item in candidates:
            doc_terms = set(_tokens(item["content"]))
            coverage = len(terms & doc_terms) / len(terms) if terms else 0.0
            bm25_norm = item["bm25"] / max_bm25 if max_bm25 > 0 else 0.0
            score = _LOCAL_COVERAGE_WEIGHT * coverage + _LOCAL_BM25_WEIGHT * bm25_norm
            scored.append({**item, "coverage": coverage, "score": _clamp(score)})
        return scored

    # --- JEV ------------------------------------------------------------
    @staticmethod
    def _jev_configured() -> bool:
        return bool(os.environ.get("SAG2_JEV_URL") and os.environ.get("SAG2_JEV_MODEL"))

    async def _jev_scores(
        self, query: str, candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]] | None:
        """调用 JEV 做证据判定；任何失败返回 None，由调用方回退本地重排。"""
        url = (os.environ.get("SAG2_JEV_URL") or "").rstrip("/")
        model = os.environ.get("SAG2_JEV_MODEL") or ""
        key = os.environ.get("SAG2_JEV_KEY") or ""
        if not url or not model:
            return None
        endpoint = url if url.endswith("/chat/completions") else f"{url}/chat/completions"

        payload_candidates = [
            {"chunk_id": item["chunk_id"], "content": item["content"][:1200]} for item in candidates
        ]
        prompt = (
            "你是检索证据判定器（JEV）。判断下列每个候选片段能否回答用户问题，"
            "给出 0 到 1 的相关性分数（1=直接回答，0=无关）。"
            '只输出 JSON：{"scores":[{"chunk_id":"...","score":0.0}]}。\n\n'
            f"问题：{query}\n\n候选：{json.dumps(payload_candidates, ensure_ascii=False)}"
        )
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
        }
        timeout = float(os.environ.get("SAG2_JEV_TIMEOUT") or 10.0)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(endpoint, json=body, headers=headers)
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
            scores = self._parse_jev(content)
        except Exception:  # noqa: BLE001  JEV 不可用时静默回退
            logger.info("sag2 JEV 判定失败，回退本地重排", exc_info=True)
            return None
        if not scores:
            return None

        merged: list[dict[str, Any]] = []
        for item in candidates:
            if item["chunk_id"] not in scores:
                # 未判定的候选保留本地分，但压到判定结果之下
                merged.append({**item, "score": item["score"] * 0.5, "jev": 0.0})
                continue
            value = _clamp(scores[item["chunk_id"]])
            merged.append({**item, "jev": value, "score": value})
        return merged

    @staticmethod
    def _parse_jev(content: Any) -> dict[str, float]:
        if not isinstance(content, str):
            return {}
        text = content.strip()
        if text.startswith("```"):
            text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        try:
            data = json.loads(text)
        except ValueError:
            return {}

        raw: Any = data.get("scores") if isinstance(data, dict) else data
        result: dict[str, float] = {}
        if isinstance(raw, dict):
            for chunk_id, score in raw.items():
                try:
                    result[str(chunk_id)] = float(score)
                except (TypeError, ValueError):
                    continue
        elif isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                chunk_id = item.get("chunk_id") or item.get("id")
                if chunk_id is None:
                    continue
                try:
                    result[str(chunk_id)] = float(item.get("score"))
                except (TypeError, ValueError):
                    continue
        return result

    # --- 删除 / 健康 ----------------------------------------------------
    async def delete(self, kb_id: str, chunk_ids: list[str]) -> None:
        if not chunk_ids:
            return
        cfg = await self._delete_config(kb_id)
        path = self._db_path(kb_id, cfg)
        if not path.exists():
            return
        ids = [str(item) for item in chunk_ids]
        try:
            await asyncio.to_thread(self._delete_sync, path, ids)
        except Exception:  # noqa: BLE001
            logger.warning("sag2 删除失败：%s", path, exc_info=True)

    async def _delete_config(self, kb_id: str) -> Sag2Config:
        """delete 接口不接收 config，尽量复用该 KB 已保存的 sag2 引擎配置。"""
        cfg = self._config(None)
        if self.session is None:
            return cfg
        try:
            import uuid as _uuid

            from sqlalchemy import text

            row = (
                await self.session.execute(
                    text(
                        "SELECT config FROM engine_config"
                        " WHERE kb_id = :kb AND engine = 'sag2' LIMIT 1"
                    ),
                    {"kb": _uuid.UUID(str(kb_id))},
                )
            ).first()
        except Exception:  # noqa: BLE001  session 不可用/无配置时回落默认路径
            return cfg
        if row is not None and isinstance(row[0], dict):
            return self._config(row[0])
        return cfg

    def _delete_sync(self, path: Path, ids: list[str]) -> None:
        placeholders = ",".join("?" for _ in ids)
        # 文件在调用前已存在；这里需要可写连接（create=False 是只读模式）
        conn = self._connect(path, create=True)
        try:
            with conn:
                conn.execute(
                    f"DELETE FROM chunks_fts WHERE chunk_id IN ({placeholders})"
                    f" OR document_id IN ({placeholders})",
                    [*ids, *ids],
                )
                conn.execute(
                    f"DELETE FROM chunks WHERE chunk_id IN ({placeholders})"
                    f" OR document_id IN ({placeholders})",
                    [*ids, *ids],
                )
        finally:
            conn.close()

    async def health(self) -> Health:
        cfg = self._config(None)
        details: dict[str, Any] = {"engine": "sag2", "path": cfg.path}

        def probe() -> bool:
            # 内存库：不创建任何 KB 文件，只验证 SQLite 与 FTS5 可用
            conn = sqlite3.connect(":memory:", timeout=5.0)
            try:
                conn.execute("SELECT 1").fetchone()
                conn.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
                return True
            finally:
                conn.close()

        try:
            ok = await asyncio.to_thread(probe)
        except Exception as exc:  # noqa: BLE001
            return Health(ok=False, message=str(exc), details=details)
        if not ok:
            return Health(ok=False, message="sqlite fts5 unavailable", details=details)
        return Health(ok=True, message="sqlite fts5 ready", details=details)
