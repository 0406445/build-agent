"""检索编排（R366/R378）：查询改写（含多轮指代消解）→ 多查询 / 多引擎 → RRF 融合
→ 相关度 → 精排（Rerank）→ 压缩 → 拒答判定。

约定：
- `retrieve()` 保持旧签名兼容（位置参数 `session, kb_id, query, top_k, engines` 不变），
  新增能力全部是关键字参数，默认关闭，默认行为与旧实现一致（不做 LLM 调用、不重排）；
- `fused[i]["score"]` 是 [0,1] 的相关度（可用于 `min_score` 拒答阈值），
  `fused[i]["rrf"]` 是 Reciprocal Rank Fusion 排序分；
  开启 rerank 且生效时 `fused[i]["rerank_score"]` 为精排分，`score` 取两者较大值；
- `filters` 支持 `document_ids / document_id / exclude_document_ids / labels`：
  文档过滤透传给各引擎，`labels`（chunk/document 标注）在融合后按白名单过滤；
- 失败不阻塞：单个引擎异常只记 `chunk_hits[].error`，改写/重排失败分别回退原 query / RRF。
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import re
import time
import uuid as uuid_lib
from collections import OrderedDict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.engines import Capability, get_engine
from app.models import Chunk, Document, EngineConfig, Label
from app.services.context_builder import build_context
from app.services.query_rewrite import normalize_history, rewrite_query
from app.services.rerank import rerank_documents

logger = logging.getLogger(__name__)

RRF_K = 60
# 向量引擎的余弦相似度：低于 FLOOR 视为不相关，高于 FULL 视为强相关
VECTOR_SIM_FLOOR = 0.55
VECTOR_SIM_FULL = 0.85
COMPRESS_MAX_CHARS = 600
_HIT_PREVIEW_CHARS = 300

_ASCII_WORD = re.compile(r"[a-zA-Z0-9_]+")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_SENTENCE_END = re.compile(r"(?<=[。！？!?；;\n])")

_RETRIEVAL_CACHE: OrderedDict[str, tuple[float, dict[str, Any], list[dict[str, Any]]]] = OrderedDict()


def clear_retrieval_cache() -> None:
    """索引/文档/标注变更后清空检索缓存。"""
    _RETRIEVAL_CACHE.clear()


def _cache_key(
    kb_id: str,
    query: str,
    top_k: int,
    engines: list[str] | None,
    *,
    rewrite: bool,
    multi_query: bool,
    hyde: bool,
    compression: bool,
    min_score: float,
    rerank: bool,
    rerank_top_n: int | None,
    filters: dict[str, Any] | None,
    history: list[dict[str, str]] | None,
) -> str:
    payload = {
        "kb_id": kb_id,
        "query": query,
        "top_k": top_k,
        "engines": sorted(engines) if engines else None,
        "rewrite": rewrite,
        "multi_query": multi_query,
        "hyde": hyde,
        "compression": compression,
        "min_score": min_score,
        "rerank": rerank,
        "rerank_top_n": rerank_top_n,
        "filters": filters or {},
        "history": normalize_history(history),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _cache_get(key: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    entry = _RETRIEVAL_CACHE.get(key)
    if entry is None:
        return None
    created, stages, fused = entry
    ttl = float(getattr(get_settings(), "retrieval_cache_ttl_s", 0.0))
    if ttl <= 0 or time.monotonic() - created > ttl:
        _RETRIEVAL_CACHE.pop(key, None)
        return None
    _RETRIEVAL_CACHE.move_to_end(key)
    return copy.deepcopy(stages), copy.deepcopy(fused)


def _cache_put(key: str, stages: dict[str, Any], fused: list[dict[str, Any]]) -> None:
    settings = get_settings()
    ttl = float(getattr(settings, "retrieval_cache_ttl_s", 0.0))
    if ttl <= 0:
        return
    _RETRIEVAL_CACHE[key] = (time.monotonic(), copy.deepcopy(stages), copy.deepcopy(fused))
    _RETRIEVAL_CACHE.move_to_end(key)
    limit = max(1, int(getattr(settings, "retrieval_cache_size", 128)))
    while len(_RETRIEVAL_CACHE) > limit:
        _RETRIEVAL_CACHE.popitem(last=False)


def query_terms(text: str) -> list[str]:
    """抽取用于覆盖度/压缩的词项：ASCII 单词 + 中文二元组（免分词依赖）。"""
    terms: list[str] = []
    seen: set[str] = set()
    for word in _ASCII_WORD.findall(text.lower()):
        if len(word) > 1 and word not in seen:
            seen.add(word)
            terms.append(word)
    for run in _CJK_RUN.findall(text):
        pieces = [run] if len(run) == 1 else [run[i : i + 2] for i in range(len(run) - 1)]
        for piece in pieces:
            if piece not in seen:
                seen.add(piece)
                terms.append(piece)
    return terms


def lexical_coverage(terms: list[str], content: str) -> float:
    """query 词项在正文中的命中比例，[0,1]。"""
    if not terms or not content:
        return 0.0
    haystack = content.lower()
    hits = sum(1 for term in terms if term in haystack)
    return hits / len(terms)


def compress_content(
    content: str, terms: list[str], max_chars: int = COMPRESS_MAX_CHARS
) -> str:
    """抽取式压缩：只保留命中 query 词项的句子，超长截断（不调 LLM）。"""
    if len(content) <= max_chars:
        return content
    sentences = [s for s in _SENTENCE_END.split(content) if s.strip()]
    kept = [s for s in sentences if any(t in s.lower() for t in terms)]
    if not kept:
        kept = sentences[:2]
    out = ""
    for sentence in kept:
        if out and len(out) + len(sentence) > max_chars:
            break
        out += sentence
    return out.strip()[:max_chars] or content[:max_chars]


def _semantic_score(sim: float) -> float:
    settings = get_settings()
    floor = float(getattr(settings, "vector_sim_floor", VECTOR_SIM_FLOOR))
    full = float(getattr(settings, "vector_sim_full", VECTOR_SIM_FULL))
    if full <= floor:
        full = floor + 0.01
    if sim <= floor:
        return 0.0
    return min(1.0, (sim - floor) / (full - floor))


def _relevance(terms: list[str], content: str, vector_sim: float) -> float:
    """相关度 = max(词面覆盖, 向量语义分)，都落在 [0,1]。

    取 max 是为了"命中词"或"语义接近"任一成立即算相关；两者都没有则判 0，
    这样 `min_score` 才能拦住"引擎兜底返回、实际不相关"的结果。
    """
    return round(min(1.0, max(lexical_coverage(terms, content), _semantic_score(vector_sim))), 4)


def _merge_hit(
    fused: dict[str, dict[str, Any]],
    hit: Any,
    rank: int,
    engine_name: str,
    is_vector: bool,
    weight: float = 1.0,
) -> None:
    item = fused.get(hit.chunk_id)
    if item is None:
        item = {
            "chunk_id": hit.chunk_id,
            "document_id": hit.document_id,
            "score": 0.0,
            "rrf": 0.0,
            "sources": [],
            "engine_scores": {},
            "content": hit.content,
            "vector_sim": 0.0,
        }
        fused[hit.chunk_id] = item
    # RRF：每一条 (查询变体, 引擎) 结果列表各贡献 weight/(k+rank)
    item["rrf"] += max(0.0, float(weight)) / (RRF_K + rank)
    if engine_name not in item["sources"]:
        item["sources"].append(engine_name)
    item["engine_scores"][engine_name] = round(
        max(float(item["engine_scores"].get(engine_name, 0.0)), float(hit.score)), 6
    )
    if is_vector:
        item["vector_sim"] = max(float(item["vector_sim"]), float(hit.score))


async def retrieve(
    session: AsyncSession,
    kb_id: str,
    query: str,
    top_k: int = 8,
    engines: list[str] | None = None,
    *,
    rewrite: bool = False,
    multi_query: bool = False,
    hyde: bool = False,
    compression: bool = False,
    min_score: float = 0.0,
    rerank: bool = False,
    rerank_top_n: int | None = None,
    filters: dict[str, Any] | None = None,
    history: list[dict[str, str]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    cache_key = _cache_key(
        kb_id,
        query,
        top_k,
        engines,
        rewrite=rewrite,
        multi_query=multi_query,
        hyde=hyde,
        compression=compression,
        min_score=min_score,
        rerank=rerank,
        rerank_top_n=rerank_top_n,
        filters=filters,
        history=history,
    )
    cached = _cache_get(cache_key)
    if cached is not None:
        stages, fused = cached
        stages["cache"] = {"hit": True, "ttl_s": float(get_settings().retrieval_cache_ttl_s)}
        latency = int((stages.get("timings") or {}).get("total_ms") or 0)
        return stages, fused, latency

    total_started = time.monotonic()
    timings: dict[str, Any] = {"rewrite_ms": 0, "rerank_ms": 0, "engines": {}}
    result = await _retrieve_inner(
        session,
        kb_id,
        query,
        top_k=top_k,
        engines=engines,
        rewrite=rewrite,
        multi_query=multi_query,
        hyde=hyde,
        compression=compression,
        min_score=min_score,
        rerank=rerank,
        rerank_top_n=rerank_top_n,
        filters=filters,
        history=history,
        timings=timings,
    )
    stages, fused = result
    total_ms = int((time.monotonic() - total_started) * 1000)
    timings["total_ms"] = total_ms
    stages["timings"] = timings
    stages["cache"] = {"hit": False, "ttl_s": float(get_settings().retrieval_cache_ttl_s)}
    _cache_put(cache_key, stages, fused)
    return stages, fused, total_ms


def _uuid_or_none(value: Any) -> uuid_lib.UUID | None:
    if isinstance(value, uuid_lib.UUID):
        return value
    try:
        return uuid_lib.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _parse_label_conditions(filters: dict[str, Any]) -> list[dict[str, Any]]:
    """把 `filters.labels` 规整成条件列表：[{key, value, status}]。

    支持两种写法：`[{"key": "topic", "value": "退款"}]` 或简写 `{"topic": "退款"}`。
    """
    raw = filters.get("labels")
    if not raw:
        return []
    conditions: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        for key, value in raw.items():
            conditions.append({"key": str(key), "value": value, "status": "approved"})
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("key"):
                conditions.append(
                    {
                        "key": str(item["key"]),
                        "value": item.get("value"),
                        "status": str(item.get("status") or "approved"),
                    }
                )
    return conditions


def _label_value_matches(actual: Any, expected: Any) -> bool:
    if expected is None:
        return True
    if isinstance(expected, list):
        return any(_label_value_matches(actual, item) for item in expected)
    if isinstance(actual, list):
        return any(_label_value_matches(item, expected) for item in actual)
    if actual == expected:
        return True
    return str(actual).strip() == str(expected).strip()


async def _resolve_label_chunks(
    session: AsyncSession, kb_id: str, conditions: list[dict[str, Any]]
) -> set[str] | None:
    """按标注条件求允许的 chunk_id 交集；无条件返回 None，无匹配返回空集。

    条件之间是 AND；同一条件内 value 为列表时是 OR。
    同时支持 target_type=chunk 与 target_type=document 的标注（文档标注展开到其 chunk）。
    """
    if not conditions:
        return None
    kb_uuid = _uuid_or_none(kb_id)
    if kb_uuid is None:
        return set()
    allowed: set[str] | None = None
    for condition in conditions:
        stmt = select(Label).where(
            Label.kb_id == kb_uuid,
            Label.key == condition["key"],
            Label.target_type.in_(("chunk", "document")),
        )
        status = condition.get("status") or "approved"
        if status.lower() != "any":
            stmt = stmt.where(Label.status == status)
        rows = list((await session.scalars(stmt)).all())
        matched = [row for row in rows if _label_value_matches(row.value, condition["value"])]
        chunk_ids = {str(row.target_id) for row in matched if row.target_type == "chunk"}
        doc_ids = [
            _uuid_or_none(row.target_id) for row in matched if row.target_type == "document"
        ]
        doc_uuids = [item for item in doc_ids if item is not None]
        if doc_uuids:
            doc_chunks = await session.scalars(
                select(Chunk.id).where(
                    Chunk.kb_id == kb_uuid, Chunk.document_id.in_(doc_uuids)
                )
            )
            chunk_ids |= {str(item) for item in doc_chunks.all()}
        allowed = chunk_ids if allowed is None else (allowed & chunk_ids)
    return allowed or set()


def _engine_filters(filters: dict[str, Any] | None) -> dict[str, Any] | None:
    """只把引擎认识的文档过滤键透传下去（labels 在融合后按白名单处理）。"""
    if not filters:
        return None
    payload: dict[str, Any] = {}
    for key in ("document_ids", "document_id"):
        if filters.get(key):
            payload[key] = filters[key]
    return payload or None


async def _search_one(
    kb_id: str,
    engine_name: str,
    config_data: dict[str, Any],
    variant: str,
    top_k: int,
    engine_filters: dict[str, Any] | None,
) -> dict[str, Any]:
    """单次引擎检索；使用独立 session 以支持多引擎并发。"""
    started = time.monotonic()
    hits: list[Any] = []
    error: str | None = None
    is_vector = False
    try:
        async with SessionLocal() as search_session:
            engine = get_engine(engine_name, session=search_session)
            hits = await engine.search(
                kb_id,
                variant,
                top_k=top_k,
                filters=engine_filters,
                config=config_data,
            )
            is_vector = bool(
                Capability.VECTOR in (getattr(engine, "capabilities", None) or set())
            )
    except Exception as exc:  # noqa: BLE001 单引擎失败不影响其它引擎
        logger.warning("engine %s search failed: %s", engine_name, exc)
        error = f"{type(exc).__name__}: {exc}"[:200]
    return {
        "hits": hits,
        "error": error,
        "is_vector": is_vector,
        "elapsed": int((time.monotonic() - started) * 1000),
    }


async def _attach_chunk_meta(
    session: AsyncSession, items: list[dict[str, Any]]
) -> None:
    """给最终命中补 ordinal/heading，供上下文相邻合并使用。"""
    if not items:
        return
    ids = [item for item in (_uuid_or_none(item.get("chunk_id")) for item in items) if item]
    if not ids:
        return
    try:
        rows = (
            await session.execute(
                select(Chunk.id, Chunk.ordinal, Chunk.heading, Chunk.meta).where(
                    Chunk.id.in_(ids)
                )
            )
        ).all()
        by_id = {str(row.id): row for row in rows}
        for item in items:
            row = by_id.get(str(item.get("chunk_id")))
            if row is None:
                continue
            item["ordinal"] = int(row.ordinal or 0)
            item["heading"] = row.heading
            meta = row.meta if isinstance(row.meta, dict) else {}
            parent = meta.get("parent") if isinstance(meta.get("parent"), dict) else None
            if parent:
                item["parent"] = parent
                item["parent_key"] = parent.get("key")
                item["parent_content"] = parent.get("content")
                item["parent_heading"] = parent.get("heading")
    except Exception:  # noqa: BLE001 元数据补全失败不影响检索
        logger.warning("attach chunk meta failed", exc_info=True)


async def _retrieve_inner(
    session: AsyncSession,
    kb_id: str,
    query: str,
    *,
    top_k: int,
    engines: list[str] | None,
    rewrite: bool,
    multi_query: bool,
    hyde: bool,
    compression: bool,
    min_score: float,
    rerank: bool,
    rerank_top_n: int | None,
    filters: dict[str, Any] | None,
    history: list[dict[str, str]] | None,
    timings: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    settings = get_settings()
    engine_weights = dict(getattr(settings, "engine_weights", {}) or {})
    filters = filters or {}
    turns = normalize_history(history)
    configs = list(
        (
            await session.scalars(
                select(EngineConfig).where(
                    EngineConfig.kb_id == kb_id, EngineConfig.enabled.is_(True)
                )
            )
        ).all()
    )
    if not configs:
        configs = [EngineConfig(kb_id=kb_id, engine="pg_bm25", config={}, enabled=True)]
    if engines:
        configs = [config for config in configs if config.engine in engines]

    # --- 1. 查询改写（带历史时先做多轮指代消解）---------------------------
    rewrite_enabled = bool(rewrite or multi_query or hyde)
    rewrite_stage: dict[str, Any] = {
        "enabled": rewrite_enabled,
        "queries": [query],
        "hyde": None,
        "standalone": None,
        "history_messages": len(turns),
        "source": "off",
    }
    search_queries: list[str] = [query]
    base_query = query
    if rewrite_enabled:
        started = time.monotonic()
        rewritten = await rewrite_query(query, want_hyde=hyde, history=turns or None)
        timings["rewrite_ms"] = int((time.monotonic() - started) * 1000)
        rewrite_stage.update(
            {
                "queries": list(rewritten.queries),
                "hyde": rewritten.hyde,
                "standalone": rewritten.standalone,
                "source": rewritten.source,
                "error": rewritten.error,
            }
        )
        # rewrite=True 本身就意味着用变体做多路召回；multi_query 单独给也视作开启
        if multi_query or rewrite:
            search_queries = list(rewritten.queries)
        if hyde and rewritten.hyde:
            search_queries.append(rewritten.hyde)
        base_query = rewritten.standalone or query

    # --- 2. 多查询 × 多引擎召回 ------------------------------------------
    engine_filters = _engine_filters(filters)
    chunk_hits: list[dict[str, Any]] = []
    fused: dict[str, dict[str, Any]] = {}
    lists = 0
    specs = [
        (variant, config.engine, dict(config.config or {}))
        for variant in search_queries
        for config in configs
    ]
    concurrency = max(1, int(getattr(settings, "retrieval_concurrency", 4)))
    semaphore = asyncio.Semaphore(concurrency)

    async def _run(spec: tuple[str, str, dict[str, Any]]) -> dict[str, Any]:
        variant, engine_name, config_data = spec
        async with semaphore:
            return await _search_one(
                str(kb_id), engine_name, config_data, variant, top_k, engine_filters
            )

    results = await asyncio.gather(*(_run(spec) for spec in specs)) if specs else []
    for (variant, engine_name, _config), outcome in zip(specs, results, strict=False):
        hits = outcome["hits"]
        error = outcome["error"]
        is_vector = bool(outcome["is_vector"])
        elapsed = int(outcome["elapsed"])
        timings["engines"][engine_name] = (
            int(timings["engines"].get(engine_name, 0)) + elapsed
        )
        group: dict[str, Any] = {
            "engine": engine_name,
            "query": variant,
            "hits": [
                {
                    "chunk_id": hit.chunk_id,
                    "document_id": hit.document_id,
                    "score": hit.score,
                    "content": hit.content[:_HIT_PREVIEW_CHARS],
                    "metadata": hit.metadata,
                }
                for hit in hits
            ],
        }
        if error:
            group["error"] = error
        chunk_hits.append(group)
        if hits:
            lists += 1
        weight = float(engine_weights.get(engine_name, 1.0))
        for rank, hit in enumerate(hits, start=1):
            _merge_hit(fused, hit, rank, engine_name, is_vector, weight)

    # --- 3. 过滤（文档 / 标签白名单）→ RRF 融合 + 相关度 + 精排 + 压缩 -----
    fusion_started = time.monotonic()
    filter_stage: dict[str, Any] = {
        "document_ids": filters.get("document_ids"),
        "exclude_document_ids": filters.get("exclude_document_ids"),
        "labels": _parse_label_conditions(filters),
        "principals": filters.get("principals") or filters.get("principal"),
        "allowed_chunks": None,
        "filtered_out": 0,
        "acl_filtered": 0,
    }
    raw_docs = filters.get("document_ids")
    if raw_docs is None and filters.get("document_id"):
        raw_docs = [filters["document_id"]]
    allowed_docs = {str(item) for item in raw_docs} if raw_docs else None
    excluded_docs = {str(item) for item in (filters.get("exclude_document_ids") or [])}
    label_allowed = await _resolve_label_chunks(session, kb_id, filter_stage["labels"])
    if label_allowed is not None:
        filter_stage["allowed_chunks"] = len(label_allowed)

    if allowed_docs is not None or excluded_docs or label_allowed is not None:
        kept: dict[str, dict[str, Any]] = {}
        for key, item in fused.items():
            doc_id = str(item.get("document_id") or "")
            if allowed_docs is not None and doc_id not in allowed_docs:
                continue
            if doc_id in excluded_docs:
                continue
            if label_allowed is not None and str(item.get("chunk_id")) not in label_allowed:
                continue
            kept[key] = item
        filter_stage["filtered_out"] = len(fused) - len(kept)
        fused = kept

    # 文档级 ACL：Document.meta.acl = ["team-a", "public"]；未设置视为公开
    raw_principals = filter_stage.get("principals")
    if isinstance(raw_principals, str):
        principals = [raw_principals]
    elif isinstance(raw_principals, list):
        principals = [str(item) for item in raw_principals if str(item).strip()]
    else:
        principals = []
    if principals and fused:
        doc_ids = {
            _uuid_or_none(item.get("document_id"))
            for item in fused.values()
        }
        doc_uuids = [item for item in doc_ids if item is not None]
        acl_by_doc: dict[str, list[str]] = {}
        if doc_uuids:
            rows = (
                await session.execute(
                    select(Document.id, Document.meta).where(Document.id.in_(doc_uuids))
                )
            ).all()
            for row in rows:
                meta = row.meta if isinstance(row.meta, dict) else {}
                raw_acl = meta.get("acl") or meta.get("allowed_principals") or []
                if isinstance(raw_acl, str):
                    raw_acl = [raw_acl]
                acl_by_doc[str(row.id)] = [str(value) for value in raw_acl] if isinstance(raw_acl, list) else []
        kept_acl: dict[str, dict[str, Any]] = {}
        for key, item in fused.items():
            doc_id = str(item.get("document_id") or "")
            acl = acl_by_doc.get(doc_id, [])
            if not acl or "public" in acl or "*" in acl:
                kept_acl[key] = item
                continue
            if set(acl) & set(principals):
                kept_acl[key] = item
        filter_stage["acl_filtered"] = len(fused) - len(kept_acl)
        fused = kept_acl

    terms = query_terms(base_query)
    candidates = len(fused)
    for item in fused.values():
        item["score"] = _relevance(terms, item["content"], item["vector_sim"])
    ranked = sorted(
        fused.values(), key=lambda item: (item["rrf"], item["score"]), reverse=True
    )

    # --- 3.1 精排（可选；失败回退 RRF 顺序）--------------------------------
    rerank_stage: dict[str, Any] = {
        "enabled": bool(rerank),
        "applied": False,
        "provider": None,
        "model": None,
        "candidates": 0,
        "error": None,
    }
    if rerank and ranked:
        settings = get_settings()
        pool_size = rerank_top_n or settings.rerank_max_candidates
        pool = ranked[: max(1, min(int(pool_size), len(ranked)))]
        outcome = await rerank_documents(base_query, pool)
        rerank_stage.update(
            {
                "applied": outcome.applied,
                "provider": outcome.provider,
                "model": outcome.model,
                "candidates": len(pool),
                "error": outcome.error,
            }
        )
        timings["rerank_ms"] = outcome.ms
        if outcome.applied:
            for item in pool:
                value = outcome.scores.get(str(item["chunk_id"]))
                if value is None:
                    continue
                item["rerank_score"] = round(float(value), 6)
                item["score"] = round(min(1.0, max(float(item["score"]), float(value))), 4)
            pool.sort(
                key=lambda it: (
                    float(it.get("rerank_score", -1.0)),
                    float(it["rrf"]),
                    float(it["score"]),
                ),
                reverse=True,
            )
            ranked = pool + ranked[len(pool) :]

    requested_min = float(min_score)
    relative_floor = (
        float(getattr(settings, "retrieval_relative_min_score", 0.0))
        if requested_min > 0
        else 0.0
    )
    top_candidate = max((float(item["score"]) for item in ranked), default=0.0)
    effective_min = max(requested_min, round(top_candidate * relative_floor, 4))
    matched = [item for item in ranked if item["score"] >= effective_min]
    fused_list = matched[:top_k]

    compression_stage: dict[str, Any] = {
        "enabled": bool(compression),
        "chars_before": 0,
        "chars_after": 0,
    }
    if compression:
        for item in fused_list:
            before = len(item["content"])
            item["content"] = compress_content(item["content"], terms)
            compression_stage["chars_before"] += before
            compression_stage["chars_after"] += len(item["content"])

    for item in fused_list:
        item.pop("vector_sim", None)
        item["rrf"] = round(float(item["rrf"]), 6)

    await _attach_chunk_meta(session, fused_list)
    context_payload = build_context(
        fused_list,
        max_items=int(getattr(settings, "context_max_items", 8)),
        token_budget=int(getattr(settings, "context_token_budget", 2400)),
        max_per_document=int(getattr(settings, "context_max_per_document", 2)),
        merge_adjacent=bool(getattr(settings, "context_merge_adjacent", True)),
        expand_parent=bool(getattr(settings, "context_expand_parent", True)),
    )

    top_score = max((item["score"] for item in fused_list), default=0.0)
    refused = not fused_list or top_score < effective_min
    timings["fusion_ms"] = int((time.monotonic() - fusion_started) * 1000)

    stages: dict[str, Any] = {
        "clean": {"query": query, "base_query": base_query},
        "rewrite": rewrite_stage,
        "filters": filter_stage,
        "chunk_hits": chunk_hits,
        "fused": fused_list,
        "fusion": {
            "strategy": "rrf",
            "k": RRF_K,
            "lists": lists,
            "queries": len(search_queries),
            "candidates": candidates,
            "returned": len(fused_list),
            "min_score": requested_min,
            "requested_min_score": requested_min,
            "relative_floor": relative_floor,
            "effective_min_score": effective_min,
            "top_score": round(top_score, 6),
            "weights": engine_weights,
            "reranked": bool(rerank_stage["applied"]),
        },
        "rerank": rerank_stage,
        "compression": compression_stage,
        "refused": refused,
        "context": context_payload["items"],
        "context_meta": {
            "tokens": context_payload["tokens"],
            "token_budget": context_payload["token_budget"],
            "truncated": context_payload["truncated"],
            "documents": context_payload["documents"],
            "chunks": context_payload["chunks"],
            "max_items": context_payload["max_items"],
            "max_per_document": context_payload["max_per_document"],
            "merge_adjacent": context_payload["merge_adjacent"],
            "expand_parent": context_payload.get("expand_parent", False),
            "injection_flags": context_payload.get("injection_flags", []),
        },
    }
    return stages, fused_list
