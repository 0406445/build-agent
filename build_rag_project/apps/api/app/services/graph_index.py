"""Graph RAG 索引（R361）：每个 KB 一份「chunk ↔ 词项」共现图 JSON。

落盘位置：`<data_root>/graph/<kb_id>.json`，`data_root` 默认与 `UPLOAD_DIR` 同级
（`apps/api/data` → `apps/api/data/graph`），可用引擎配置 `data_dir` 覆盖。

图结构（无向二部图的显式存储）：

    nodes: {"c:<chunk_id>": {type, document_id, ordinal, heading, terms},
            "t:<term>":    {type, label, df}}
    edges: [{source: "c:<chunk_id>", target: "t:<term>", weight: TF}]

建图：jieba 分词 → 去停用词/纯数字/单字 → 每 chunk 取 TF 最高的 top N 个词项，
每个 (chunk, 词项) 一条边，权重 = 该词在 chunk 内的词频。

检索（1-hop）：query 分词 → 命中词项节点 → 取相邻 chunk → 按「query 词覆盖 + 边权重」打分；
图里没命中时由适配器做 LIKE 粗筛兜底。不引入新依赖，也不需要 embedding。
"""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Iterable
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

GRAPH_VERSION = 1
DIR_NAME = "graph"
DEFAULT_TOP_TERMS = 8
DEFAULT_MIN_TERM_LEN = 2
# 边权重归一化上限：单 chunk 内一个词最多按 TF=4 计入强度
STRENGTH_CAP = 4.0

_WS = re.compile(r"\s+")
_ASCII_WORD = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")

STOPWORDS = frozenset(
    """
    的 了 和 是 在 有 与 及 或 也 都 就 而 但 被 把 对 从 向 为 以 于 之 其 此 该 这 那
    我 你 他 她 它 我们 你们 他们 您 请 一个 一些 什么 怎么 如何 是否 如果 因为 所以
    但是 而且 并且 同时 还是 或者 不是 没有 这样 那样 以及 已经 目前 进行 通过 关于
    """.split()
)

_JIEBA: Any = None
_JIEBA_FAILED = False
_SINGLE_CJK = re.compile(r"^[\u4e00-\u9fff]$")
# 单字功能词：遇到就断开单字合并，避免拼出「已到账和」这类跨界噪声
_CHAR_STOP = frozenset(
    "的了和是在有与及或也都就而但被把对从向为以于之其此该这那我你他她它您请个等若并还再很将已未可"
)


def _merge_single_chars(tokens: list[str], max_len: int = 4) -> list[str]:
    """把连续的单字中文合并成一个词。

    jieba 词典里没有「到账」「入账」这类词时会切成「到」+「账」，
    按单字过滤会把真正的检索词丢掉；这里把相邻的实字拼回来（≤4 字），
    遇到功能字（的/了/和/已…）或非中文 token 就断开，孤字仍会被长度过滤丢弃。
    """
    out: list[str] = []
    buffer = ""

    def flush() -> None:
        nonlocal buffer
        if buffer:
            out.append(buffer)
            buffer = ""

    for token in tokens:
        if _SINGLE_CJK.match(token or ""):
            if token in _CHAR_STOP:
                flush()
                continue
            buffer += token
            if len(buffer) >= max_len:
                flush()
            continue
        flush()
        out.append(token)
    flush()
    return out


def _jieba() -> Any:
    """懒加载 jieba（首次 import 约 1s，不放进模块导入期）。"""
    global _JIEBA, _JIEBA_FAILED
    if _JIEBA is not None or _JIEBA_FAILED:
        return _JIEBA
    try:
        import jieba

        _JIEBA = jieba
    except Exception:  # noqa: BLE001  分词缺失时用二元组兜底
        _JIEBA_FAILED = True
    return _JIEBA


# --- 路径 / 读写 -------------------------------------------------------------


def data_root(override: str | None = None) -> Path:
    if override:
        return Path(override).expanduser()
    upload = Path(get_settings().upload_dir).expanduser()
    return upload.parent / DIR_NAME


def graph_path(kb_id: str, override: str | None = None) -> Path:
    return data_root(override) / f"{kb_id}.json"


def load_graph(kb_id: str, override: str | None = None) -> dict[str, Any] | None:
    path = graph_path(kb_id, override)
    try:
        with path.open(encoding="utf-8") as handle:
            graph = json.load(handle)
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError):
        logger.warning("graphrag 图文件损坏，忽略：%s", path, exc_info=True)
        return None
    if not isinstance(graph, dict) or not _valid(graph):
        logger.warning("graphrag 图结构不符，忽略：%s", path)
        return None
    return graph


def save_graph(kb_id: str, graph: dict[str, Any], override: str | None = None) -> Path:
    path = graph_path(kb_id, override)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(graph, handle, ensure_ascii=False)
    os.replace(tmp, path)  # 原子替换，避免检索读到半截 JSON
    return path


def _valid(graph: dict[str, Any]) -> bool:
    return isinstance(graph.get("nodes"), dict) and isinstance(graph.get("edges"), list)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- 分词 -------------------------------------------------------------------


def tokenize(text: str, min_len: int = DEFAULT_MIN_TERM_LEN) -> list[str]:
    """jieba 分词 + 小写化 + 去停用词/纯数字/标点/过短词。"""
    cleaned = _WS.sub(" ", text or "")
    if not cleaned.strip():
        return []
    jieba = _jieba()
    if jieba is not None:
        raw = _merge_single_chars(jieba.lcut(cleaned))
    else:
        raw = _ASCII_WORD.findall(cleaned.lower())
        for run in _CJK_RUN.findall(cleaned):
            raw.extend(run[i : i + 2] for i in range(len(run) - 1))

    tokens: list[str] = []
    for token in raw:
        token = (token or "").strip().lower()
        if not token or token in STOPWORDS or len(token) < min_len:
            continue
        if all(ch.isdigit() or not ch.isalnum() for ch in token):
            continue
        tokens.append(token)
    return tokens


def query_terms(text: str, limit: int = 8, min_len: int = DEFAULT_MIN_TERM_LEN) -> list[str]:
    """query 词项，保序去重并截断。"""
    out: list[str] = []
    seen: set[str] = set()
    for token in tokenize(text, min_len):
        if token in seen:
            continue
        seen.add(token)
        out.append(token)
    return out[:limit]


def _top_terms(content: str, top: int, min_len: int) -> list[tuple[str, float]]:
    tokens = tokenize(content, min_len)
    if not tokens:
        return []
    counter = Counter(tokens)
    first: dict[str, int] = {}
    for index, token in enumerate(tokens):
        first.setdefault(token, index)
    # TF 降序；同频按首次出现位置（chunk 首句通常是主题句），再按长度降序
    ranked = sorted(counter.items(), key=lambda row: (-row[1], first[row[0]], -len(row[0])))
    return [(term, float(count)) for term, count in ranked[: max(1, top)]]


# --- 构建 -------------------------------------------------------------------


def _field(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def _empty_graph(kb_id: str, top_terms: int, min_term_len: int) -> dict[str, Any]:
    return {
        "kb_id": str(kb_id),
        "version": GRAPH_VERSION,
        "built_at": _now(),
        "params": {"top_terms": top_terms, "min_term_len": min_term_len},
        "nodes": {},
        "edges": [],
    }


def _chunk_key(chunk_id: str) -> str:
    return f"c:{chunk_id}"


def _term_key(term: str) -> str:
    return f"t:{term}"


def _rebuild_term_nodes(nodes: dict[str, Any], edges: list[dict[str, Any]]) -> dict[str, Any]:
    """以边为准重建词项节点（df = 邻居 chunk 数），并丢掉孤立词项。"""
    df = Counter(str(edge.get("target") or "") for edge in edges)
    terms = {
        key: {"type": "term", "label": key[2:], "df": count}
        for key, count in df.items()
        if key.startswith("t:")
    }
    chunks = {
        key: value
        for key, value in nodes.items()
        if isinstance(value, dict) and value.get("type") == "chunk"
    }
    return {**chunks, **terms}


def build_graph(
    kb_id: str,
    chunks: Iterable[Any],
    existing: dict[str, Any] | None = None,
    *,
    top_terms: int = DEFAULT_TOP_TERMS,
    min_term_len: int = DEFAULT_MIN_TERM_LEN,
    prune: bool = False,
) -> dict[str, Any]:
    """把 chunk 写入图。

    - 传入的 chunk 会整体替换它自己的旧节点/旧边（幂等重跑）；
    - 其它 chunk 沿用 `existing`；
    - `prune=True` 表示 `chunks` 是 KB 全量快照，快照外的 chunk 节点/边会被清理。
    """
    graph = (
        existing
        if (isinstance(existing, dict) and _valid(existing))
        else _empty_graph(kb_id, top_terms, min_term_len)
    )
    nodes: dict[str, Any] = dict(graph.get("nodes") or {})
    edges: list[dict[str, Any]] = [
        edge for edge in graph.get("edges") or [] if isinstance(edge, dict)
    ]

    incoming: set[str] = set()
    new_edges: list[dict[str, Any]] = []
    for chunk in chunks:
        chunk_id = str(_field(chunk, "id") or "")
        document_id = str(_field(chunk, "document_id") or "")
        content = str(_field(chunk, "content") or "")
        if not chunk_id or not document_id or not content.strip():
            continue
        incoming.add(chunk_id)
        heading = _WS.sub(" ", str(_field(chunk, "heading") or "").strip()).lstrip("#").strip()
        terms = _top_terms(content, top_terms, min_term_len)
        nodes[_chunk_key(chunk_id)] = {
            "type": "chunk",
            "document_id": document_id,
            "ordinal": int(_field(chunk, "ordinal") or 0),
            "heading": heading,
            "terms": [term for term, _ in terms],
        }
        for term, weight in terms:
            new_edges.append(
                {"source": _chunk_key(chunk_id), "target": _term_key(term), "weight": weight}
            )

    # 被重写的 chunk 旧边先丢掉，再挂新边；全量快照时旧边一律由本次重建覆盖
    if prune:
        edges = []
    else:
        edges = [edge for edge in edges if str(edge.get("source") or "")[2:] not in incoming]
    edges.extend(new_edges)

    if prune:
        nodes = {
            key: value
            for key, value in nodes.items()
            if not (value.get("type") == "chunk" and key[2:] not in incoming)
        }

    nodes = _rebuild_term_nodes(nodes, edges)
    graph.update(
        {
            "kb_id": str(kb_id),
            "version": GRAPH_VERSION,
            "params": {"top_terms": top_terms, "min_term_len": min_term_len},
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "chunks": sum(1 for node in nodes.values() if node.get("type") == "chunk"),
                "terms": sum(1 for node in nodes.values() if node.get("type") == "term"),
                "edges": len(edges),
            },
            "updated_at": _now(),
        }
    )
    graph.setdefault("built_at", _now())
    return graph


# --- 检索 -------------------------------------------------------------------


def adjacency(graph: dict[str, Any]) -> dict[str, dict[str, float]]:
    """词项 → {chunk_id: TF 权重}。"""
    adj: dict[str, dict[str, float]] = {}
    for edge in graph.get("edges") or []:
        source = str(edge.get("source") or "")
        target = str(edge.get("target") or "")
        if not source.startswith("c:") or not target.startswith("t:"):
            continue
        adj.setdefault(target[2:], {})[source[2:]] = float(edge.get("weight") or 0.0)
    return adj


def search_candidates(
    graph: dict[str, Any],
    query: str,
    *,
    max_terms: int = 8,
    partial_gap: int = 2,
) -> tuple[list[dict[str, Any]], list[str]]:
    """1-hop 图检索：返回 (候选 chunk 及分数, 实际命中的 query 词)。

    分数 = 0.7 × query 词覆盖 + 0.3 × 边权强度（都归一化到 [0,1]）。
    """
    terms = query_terms(query, limit=max_terms)
    if not terms:
        return [], []

    adj = adjacency(graph)
    if not adj:
        return [], []

    matched: dict[str, dict[str, Any]] = {}
    used_terms: list[str] = []
    for term in terms:
        factor = 1.0
        neighbours = adj.get(term)
        if not neighbours:
            # 子串兜底：query 词是某个词项节点的片段（如 退款 → 退款时效）
            merged: dict[str, float] = {}
            for node_term, chunks in adj.items():
                if node_term == term or term not in node_term:
                    continue
                if len(node_term) - len(term) > partial_gap:
                    continue
                for chunk_id, weight in chunks.items():
                    merged[chunk_id] = max(merged.get(chunk_id, 0.0), weight)
            if not merged:
                continue
            neighbours = merged
            factor = 0.6
        used_terms.append(term)
        for chunk_id, weight in neighbours.items():
            item = matched.setdefault(chunk_id, {"terms": [], "weight": 0.0})
            item["terms"].append(term)
            item["weight"] += float(weight) * factor

    if not matched:
        return [], []

    total = len(terms)
    candidates: list[dict[str, Any]] = []
    for chunk_id, item in matched.items():
        cover = len(item["terms"]) / total
        strength = min(1.0, item["weight"] / (STRENGTH_CAP * total))
        score = min(1.0, 0.7 * cover + 0.3 * strength)
        candidates.append(
            {
                "chunk_id": chunk_id,
                "score": round(score, 4),
                "terms": list(OrderedDict.fromkeys(item["terms"])),
            }
        )
    candidates.sort(key=lambda item: (-item["score"], -len(item["terms"]), item["chunk_id"]))
    return candidates, used_terms


# --- 删除 -------------------------------------------------------------------


def _as_uuid(value: Any) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def remove_chunks(kb_id: str, ids: Iterable[str], override: str | None = None) -> bool:
    """按 chunk_id 或 document_id 清理 chunk 节点、相关边与孤立词项节点。"""
    tokens = {str(item) for item in ids if str(item)}
    if not tokens:
        return False
    graph = load_graph(kb_id, override)
    if graph is None:
        return False

    nodes: dict[str, Any] = dict(graph.get("nodes") or {})
    removed: set[str] = set()
    for key, value in nodes.items():
        if not isinstance(value, dict) or value.get("type") != "chunk":
            continue
        if key[2:] in tokens or str(value.get("document_id") or "") in tokens:
            removed.add(key)
    if not removed:
        return False

    nodes = {key: value for key, value in nodes.items() if key not in removed}
    edges = [
        edge
        for edge in graph.get("edges") or []
        if isinstance(edge, dict) and str(edge.get("source") or "") not in removed
    ]
    nodes = _rebuild_term_nodes(nodes, edges)
    graph.update(
        {
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "chunks": sum(1 for node in nodes.values() if node.get("type") == "chunk"),
                "terms": sum(1 for node in nodes.values() if node.get("type") == "term"),
                "edges": len(edges),
            },
            "updated_at": _now(),
        }
    )
    save_graph(kb_id, graph, override)
    return True
