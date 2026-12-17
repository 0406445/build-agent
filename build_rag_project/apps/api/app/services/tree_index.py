"""PageIndex 树索引（R360）：每个 KB 一份两级树 JSON，供 `pageindex` 引擎导航。

落盘位置：`<data_root>/pageindex/<kb_id>.json`，`data_root` 默认取 `UPLOAD_DIR` 的
父目录（即 `apps/api/data` → `apps/api/data/pageindex`），可用引擎配置 `data_dir` 覆盖。

树结构（节点字段：id / title / summary / chunk_ids / children）：

    root
     └─ 文档节点（document_id，title=文件名）
          └─ 小节节点（chunk.heading）← chunk_ids

只有「骨架 + 摘要」落盘，正文留在 Postgres：检索命中 chunk_ids 后再回表取内容，
避免同一份文本在库里存两遍、也不会因为 chunk 人工编辑而与索引漂移。

本模块是纯文件层/纯函数，不依赖 DB 与会话层；`pageindex` 适配器负责回表与 LLM 导航。
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Iterable
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

TREE_VERSION = 1
SUMMARY_CHARS = 120
ROOT_TITLE = "知识库"
DEFAULT_HEADING = "未分节"
DIR_NAME = "pageindex"

_WS = re.compile(r"\s+")
_ASCII_WORD = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")

# 只收功能词：实体词（退款/到账/物流…）必须保留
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
    """把连续的单字中文合并成一个词（jieba 缺词时的补救，如「到」+「账」→「到账」）。

    遇到功能字（的/了/和/已…）或非中文 token 就断开，避免跨词拼出噪声。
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
    """树文件根目录；`override` 优先，否则与 `UPLOAD_DIR` 同级。"""
    if override:
        return Path(override).expanduser()
    upload = Path(get_settings().upload_dir).expanduser()
    return upload.parent / DIR_NAME


def tree_path(kb_id: str, override: str | None = None) -> Path:
    return data_root(override) / f"{kb_id}.json"


def load_tree(kb_id: str, override: str | None = None) -> dict[str, Any] | None:
    path = tree_path(kb_id, override)
    try:
        with path.open(encoding="utf-8") as handle:
            tree = json.load(handle)
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError):
        logger.warning("pageindex 树文件损坏，忽略：%s", path, exc_info=True)
        return None
    if not isinstance(tree, dict) or not _valid(tree):
        logger.warning("pageindex 树结构不符，忽略：%s", path)
        return None
    return tree


def save_tree(kb_id: str, tree: dict[str, Any], override: str | None = None) -> Path:
    path = tree_path(kb_id, override)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(tree, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path)  # 原子替换，避免检索读到半截 JSON
    return path


def _valid(tree: dict[str, Any]) -> bool:
    root = tree.get("root")
    return isinstance(root, dict) and isinstance(root.get("children"), list)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- 构建 -------------------------------------------------------------------


def _field(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def _clip(text: str, limit: int = SUMMARY_CHARS) -> str:
    cleaned = _WS.sub(" ", (text or "").strip())
    return cleaned[:limit]


def _heading(value: Any) -> str:
    text = _WS.sub(" ", str(value or "").strip()).lstrip("#").strip()
    return text or DEFAULT_HEADING


def _section_node(
    document_id: str, heading: str, items: list[tuple[int, str, str]]
) -> dict[str, Any]:
    items.sort(key=lambda row: row[0])
    chunk_ids = [chunk_id for _, chunk_id, _ in items]
    summary = _clip(" ".join(content for _, _, content in items))
    return {
        "id": f"doc:{document_id}/{heading}",
        "title": heading,
        "summary": summary,
        "chunk_ids": chunk_ids,
        "children": [],
    }


def _doc_node(
    document_id: str, title: str, sections: OrderedDict[str, list[tuple[int, str, str]]]
) -> dict[str, Any]:
    children = [_section_node(document_id, heading, items) for heading, items in sections.items()]
    chunk_ids = [chunk_id for node in children for chunk_id in node["chunk_ids"]]
    summary = _clip(" ".join(node["summary"] for node in children[:3]))
    return {
        "id": f"doc:{document_id}",
        "document_id": document_id,
        "title": title,
        "summary": summary,
        "chunk_ids": chunk_ids,
        "children": children,
    }


def _empty_tree(kb_id: str, title: str | None = None) -> dict[str, Any]:
    return {
        "kb_id": str(kb_id),
        "version": TREE_VERSION,
        "built_at": _now(),
        "root": {
            "id": "root",
            "title": title or ROOT_TITLE,
            "summary": "",
            "chunk_ids": [],
            "children": [],
        },
    }


def build_tree(
    kb_id: str,
    chunks: Iterable[Any],
    doc_titles: dict[str, str] | None = None,
    existing: dict[str, Any] | None = None,
    *,
    prune: bool = False,
    title: str | None = None,
) -> dict[str, Any]:
    """按 `document_id` + `chunk.heading` 聚合成两级树。

    - `chunks` 里出现的文档整体重建，其它文档沿用 `existing` 的节点；
    - `prune=True` 表示 `chunks` 是 KB 全量快照，快照里没有的文档节点会被丢弃。
    """
    tree = (
        existing if (isinstance(existing, dict) and _valid(existing)) else _empty_tree(kb_id, title)
    )
    doc_titles = doc_titles or {}

    grouped: OrderedDict[str, OrderedDict[str, list[tuple[int, str, str]]]] = OrderedDict()
    for chunk in chunks:
        chunk_id = str(_field(chunk, "id") or "")
        document_id = str(_field(chunk, "document_id") or "")
        content = str(_field(chunk, "content") or "")
        if not chunk_id or not document_id or not content.strip():
            continue
        ordinal = int(_field(chunk, "ordinal") or 0)
        heading = _heading(_field(chunk, "heading"))
        sections = grouped.setdefault(document_id, OrderedDict())
        sections.setdefault(heading, []).append((ordinal, chunk_id, content))

    doc_nodes: OrderedDict[str, dict[str, Any]] = OrderedDict()
    for node in tree["root"]["children"]:
        document_id = str(node.get("document_id") or "")
        if not document_id:
            continue
        if prune and document_id not in grouped:
            continue
        doc_nodes[document_id] = node

    for document_id, sections in grouped.items():
        title_text = doc_titles.get(document_id) or f"文档 {document_id[:8]}"
        doc_nodes[document_id] = _doc_node(document_id, title_text, sections)

    root = tree["root"]
    root["children"] = sorted(doc_nodes.values(), key=lambda node: str(node.get("title") or ""))
    root["chunk_ids"] = [cid for node in root["children"] for cid in node.get("chunk_ids") or []]
    root["summary"] = (
        f"{len(root['children'])} 个文档，"
        f"{sum(len(node.get('children') or []) for node in root['children'])} 个小节，"
        f"{len(root['chunk_ids'])} 个切片"
    )
    tree["kb_id"] = str(kb_id)
    tree["version"] = TREE_VERSION
    tree.setdefault("built_at", _now())
    tree["updated_at"] = _now()
    return tree


# --- 遍历 / 检索辅助 ---------------------------------------------------------


def walk(tree: dict[str, Any]) -> Iterable[tuple[dict[str, Any], list[str]]]:
    """深度优先遍历 root 之下所有节点，产出 (节点, 标题路径)。"""
    root = tree.get("root") or {}
    stack: list[tuple[dict[str, Any], list[str]]] = [
        (child, [str(child.get("title") or "")]) for child in reversed(root.get("children") or [])
    ]
    while stack:
        node, path = stack.pop()
        yield node, path
        for child in reversed(node.get("children") or []):
            stack.append((child, [*path, str(child.get("title") or "")]))


def query_terms(text: str, limit: int = 12, min_len: int = 2) -> list[str]:
    """query 词项：jieba 优先，缺失时退 ASCII 单词 + 中文二元组。"""
    terms: list[str] = []
    seen: set[str] = set()

    def push(token: str) -> None:
        token = (token or "").strip().lower()
        if not token or token in STOPWORDS or len(token) < min_len:
            return
        if all(ch.isdigit() or not ch.isalnum() for ch in token):
            return
        if token in seen:
            return
        seen.add(token)
        terms.append(token)

    jieba = _jieba()
    if jieba is not None:
        for token in _merge_single_chars(jieba.lcut(text or "")):
            push(token)
    else:
        for word in _ASCII_WORD.findall((text or "").lower()):
            push(word)
        for run in _CJK_RUN.findall(text or ""):
            if len(run) < 2:
                continue
            for index in range(len(run) - 1):
                push(run[index : index + 2])
    return terms[:limit]


def coverage(terms: list[str], text: str) -> float:
    """词项在文本里的覆盖比例，[0,1]。"""
    if not terms or not text:
        return 0.0
    haystack = text.lower()
    return sum(1 for term in terms if term in haystack) / len(terms)


def lexical_score(terms: list[str], title: str, summary: str) -> float:
    """节点词面分：标题命中权重 3，摘要命中权重 1，归一化到 [0,1]。"""
    if not terms:
        return 0.0
    title_hay = (title or "").lower()
    summary_hay = (summary or "").lower()
    title_hits = sum(1 for term in terms if term in title_hay)
    summary_hits = sum(1 for term in terms if term in summary_hay)
    return round(min(1.0, (3.0 * title_hits + summary_hits) / (3.0 * len(terms))), 4)


def node_text(node: dict[str, Any], path: list[str] | None = None) -> str:
    parts = [*(path or []), str(node.get("title") or "")]
    return " ".join(part for part in parts if part)


def describe_nodes(
    tree: dict[str, Any], terms: list[str] | None = None, limit: int = 60
) -> list[dict[str, Any]]:
    """给 LLM 的候选节点清单（id/title/path/summary），按词面分预排序。"""
    items: list[dict[str, Any]] = []
    for node, path in walk(tree):
        if not node.get("chunk_ids"):
            continue
        items.append(
            {
                "id": str(node.get("id") or ""),
                "title": str(node.get("title") or ""),
                "path": path,
                "summary": _clip(str(node.get("summary") or ""), SUMMARY_CHARS),
                "chunks": len(node.get("chunk_ids") or []),
            }
        )
    if terms:
        items.sort(
            key=lambda item: (
                -lexical_score(
                    terms, node_text({"title": item["title"]}, item["path"]), item["summary"]
                ),
                item["id"],
            )
        )
    return items[: max(1, limit)]


def nav_lexical(tree: dict[str, Any], query: str, limit: int = 3) -> list[dict[str, Any]]:
    """词面导航兜底：按节点标题+路径+摘要与 query 词项的重合度选节点。"""
    terms = query_terms(query)
    scored: list[dict[str, Any]] = []
    for node, path in walk(tree):
        if not node.get("chunk_ids"):
            continue
        score = lexical_score(terms, node_text(node, path), str(node.get("summary") or ""))
        if score <= 0:
            continue
        scored.append({"node": node, "path": path, "score": score, "id": str(node.get("id") or "")})
    scored.sort(key=lambda item: (-item["score"], item["path"]))
    return scored[: max(1, limit)]


def collect_chunks(
    tree: dict[str, Any], node_ids: Iterable[str]
) -> list[tuple[str, list[str], str]]:
    """节点 id → [(chunk_id, 标题路径, 节点 id)]，按节点顺序去重。"""
    index: dict[str, tuple[dict[str, Any], list[str]]] = {
        str(node.get("id") or ""): (node, path) for node, path in walk(tree)
    }
    out: list[tuple[str, list[str], str]] = []
    seen: set[str] = set()
    for node_id in node_ids:
        found = index.get(str(node_id))
        if found is None:
            continue
        node, path = found
        for chunk_id in node.get("chunk_ids") or []:
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            out.append((str(chunk_id), list(path), str(node_id)))
    return out


# --- 删除 -------------------------------------------------------------------


def remove_chunks(kb_id: str, ids: Iterable[str], override: str | None = None) -> bool:
    """按 chunk_id（也接受 document_id）清理节点；空节点/空文档节点自动移除。"""
    tokens = {str(item) for item in ids if str(item)}
    if not tokens:
        return False
    tree = load_tree(kb_id, override)
    if tree is None:
        return False

    root = tree["root"]
    kept_docs: list[dict[str, Any]] = []
    for doc in root.get("children") or []:
        if str(doc.get("document_id") or "") in tokens:
            continue
        sections: list[dict[str, Any]] = []
        for section in doc.get("children") or []:
            remaining = [cid for cid in section.get("chunk_ids") or [] if cid not in tokens]
            if not remaining:
                continue
            section["chunk_ids"] = remaining
            sections.append(section)
        doc["children"] = sections
        doc["chunk_ids"] = [cid for section in sections for cid in section.get("chunk_ids") or []]
        if not doc["chunk_ids"]:
            continue
        kept_docs.append(doc)

    root["children"] = kept_docs
    root["chunk_ids"] = [cid for doc in kept_docs for cid in doc.get("chunk_ids") or []]
    root["summary"] = (
        f"{len(kept_docs)} 个文档，"
        f"{sum(len(doc.get('children') or []) for doc in kept_docs)} 个小节，"
        f"{len(root['chunk_ids'])} 个切片"
    )
    tree["updated_at"] = _now()
    save_tree(kb_id, tree, override)
    return True
