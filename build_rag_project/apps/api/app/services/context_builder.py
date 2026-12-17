"""上下文组装（R379）：token 预算、相邻 chunk 合并、文档配额。

把 `retrieve()` 的 fused 命中整理成 LLM 上下文：
- 同一文档、ordinal 连续的 chunk 合并，避免把一句话切成两段；
- 每个文档最多保留 N 个上下文项，避免单文档挤占；
- 按 token 预算截断，避免超出模型上下文；
- citations 与上下文编号严格同序。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.services.prompt_guard import detect_injection


@dataclass(slots=True)
class ContextItem:
    chunk_ids: list[str]
    document_id: str
    content: str
    score: float
    heading: str | None = None
    ordinal_start: int | None = None
    ordinal_end: int | None = None
    tokens: int = 0
    sources: list[str] = field(default_factory=list)

    def to_dict(self, index: int) -> dict[str, Any]:
        return {
            "index": index,
            "chunk_id": self.chunk_ids[0] if self.chunk_ids else "",
            "chunk_ids": list(self.chunk_ids),
            "document_id": self.document_id,
            "heading": self.heading,
            "ordinal_start": self.ordinal_start,
            "ordinal_end": self.ordinal_end,
            "score": round(self.score, 6),
            "tokens": self.tokens,
            "sources": list(self.sources),
            "injection_flags": detect_injection(self.content),
            "content": self.content,
        }


def estimate_tokens(text: str) -> int:
    """粗略 token 估算：CJK 约 1 字 1 token，其他约 4 字符 1 token。"""
    if not text:
        return 0
    cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    other = max(0, len(text) - cjk)
    return max(1, int(cjk + other / 4))


def _ordinal(item: dict[str, Any]) -> int | None:
    value = item.get("ordinal")
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _content(item: dict[str, Any]) -> str:
    return str(item.get("content") or "").strip()


def _merge_document(items: list[dict[str, Any]]) -> list[ContextItem]:
    ordered = sorted(
        items,
        key=lambda item: (
            _ordinal(item) is None,
            _ordinal(item) if _ordinal(item) is not None else 0,
            -float(item.get("score") or 0.0),
        ),
    )
    merged: list[ContextItem] = []
    current: ContextItem | None = None
    for item in ordered:
        content = _content(item)
        if not content:
            continue
        ordinal = _ordinal(item)
        heading = item.get("heading") or None
        if (
            current is not None
            and ordinal is not None
            and current.ordinal_end is not None
            and ordinal == current.ordinal_end + 1
        ):
            current.chunk_ids.append(str(item.get("chunk_id") or ""))
            current.content = f"{current.content}\n\n{content}"
            current.ordinal_end = ordinal
            current.score = max(current.score, float(item.get("score") or 0.0))
            for source in item.get("sources") or []:
                if source not in current.sources:
                    current.sources.append(str(source))
            if heading and heading != current.heading:
                current.heading = heading
            continue
        current = ContextItem(
            chunk_ids=[str(item.get("chunk_id") or "")],
            document_id=str(item.get("document_id") or ""),
            content=content,
            score=float(item.get("score") or 0.0),
            heading=heading,
            ordinal_start=ordinal,
            ordinal_end=ordinal,
            sources=[str(source) for source in item.get("sources") or []],
        )
        merged.append(current)
    return merged


def build_context(
    fused: list[dict[str, Any]],
    *,
    max_items: int = 8,
    token_budget: int = 2400,
    max_per_document: int = 2,
    merge_adjacent: bool = True,
    expand_parent: bool = False,
) -> dict[str, Any]:
    """把 fused 命中整理成上下文；返回 items/context/tokens/truncated。"""
    max_items = max(1, int(max_items))
    token_budget = max(64, int(token_budget))
    max_per_document = max(1, int(max_per_document))

    groups: dict[str, list[dict[str, Any]]] = {}
    for item in fused:
        document_id = str(item.get("document_id") or "")
        groups.setdefault(document_id, []).append(item)

    candidates: list[ContextItem] = []
    for document_id, items in groups.items():
        normal_items: list[dict[str, Any]] = []
        if expand_parent:
            parent_groups: dict[str, list[dict[str, Any]]] = {}
            for item in items:
                parent_key = item.get("parent_key")
                parent_content = str(item.get("parent_content") or "").strip()
                if parent_key and parent_content:
                    parent_groups.setdefault(str(parent_key), []).append(item)
                else:
                    normal_items.append(item)
            for parent_key, parent_items in parent_groups.items():
                parent_item = parent_items[0]
                ordinals = [value for value in (_ordinal(entry) for entry in parent_items) if value is not None]
                sources: list[str] = []
                for entry in parent_items:
                    for source in entry.get("sources") or []:
                        if source not in sources:
                            sources.append(str(source))
                candidates.append(
                    ContextItem(
                        chunk_ids=[str(entry.get("chunk_id") or "") for entry in parent_items],
                        document_id=document_id,
                        content=str(parent_item.get("parent_content") or "").strip(),
                        score=max(float(entry.get("score") or 0.0) for entry in parent_items),
                        heading=parent_item.get("parent_heading") or parent_item.get("heading") or None,
                        ordinal_start=min(ordinals) if ordinals else None,
                        ordinal_end=max(ordinals) if ordinals else None,
                        sources=sources,
                    )
                )
        else:
            normal_items = list(items)
        if normal_items:
            if merge_adjacent:
                candidates.extend(_merge_document(normal_items))
            else:
                for item in normal_items:
                    content = _content(item)
                    if not content:
                        continue
                    ordinal = _ordinal(item)
                    candidates.append(
                        ContextItem(
                            chunk_ids=[str(item.get("chunk_id") or "")],
                            document_id=document_id,
                            content=content,
                            score=float(item.get("score") or 0.0),
                            heading=item.get("heading") or None,
                            ordinal_start=ordinal,
                            ordinal_end=ordinal,
                            sources=[str(source) for source in item.get("sources") or []],
                        )
                    )
    candidates.sort(key=lambda item: item.score, reverse=True)

    selected: list[ContextItem] = []
    per_document: dict[str, int] = {}
    used_tokens = 0
    truncated = False

    for item in candidates:
        if len(selected) >= max_items:
            break
        if per_document.get(item.document_id, 0) >= max_per_document:
            continue
        item.tokens = estimate_tokens(item.content)
        remaining = token_budget - used_tokens
        if remaining <= 24:
            truncated = True
            break
        if item.tokens > remaining:
            # 粗略按比例截断，保证最后一项不超预算
            keep_chars = max(80, int(len(item.content) * remaining / max(item.tokens, 1)))
            item.content = item.content[:keep_chars].rstrip()
            item.tokens = estimate_tokens(item.content)
            truncated = True
        selected.append(item)
        per_document[item.document_id] = per_document.get(item.document_id, 0) + 1
        used_tokens += item.tokens
        if used_tokens >= token_budget:
            truncated = True
            break

    items = [item.to_dict(index) for index, item in enumerate(selected, start=1)]
    context = "\n\n".join(
        f"[{item['index']}] {item['content']}" for item in items
    )
    flagged = sorted(
        {flag for item in items for flag in (item.get("injection_flags") or [])}
    )
    return {
        "items": items,
        "context": context,
        "tokens": used_tokens,
        "token_budget": token_budget,
        "truncated": truncated,
        "documents": len({item["document_id"] for item in items if item["document_id"]}),
        "chunks": sum(len(item["chunk_ids"]) for item in items),
        "max_items": max_items,
        "max_per_document": max_per_document,
        "merge_adjacent": merge_adjacent,
        "expand_parent": expand_parent,
        "injection_flags": flagged,
    }
