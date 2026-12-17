"""切片：Markdown 标题感知 + 段落/句子切分 + 重叠。"""

from __future__ import annotations

import re

CHUNK_SIZE = 600
CHUNK_OVERLAP = 80
SENTENCE_RE = re.compile(r"(?<=[。！？.!?])\s*")


def _split_long(text: str, size: int) -> list[str]:
    if len(text) <= size:
        return [text]
    sentences = SENTENCE_RE.split(text)
    parts: list[str] = []
    buffer = ""
    for sentence in sentences:
        if not sentence:
            continue
        if len(buffer) + len(sentence) <= size:
            buffer += sentence
            continue
        if buffer:
            parts.append(buffer)
        if len(sentence) > size:
            for i in range(0, len(sentence), size):
                parts.append(sentence[i : i + size])
            buffer = ""
        else:
            buffer = sentence
    if buffer:
        parts.append(buffer)
    return parts


def chunk_text(
    text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[dict[str, str | None]]:
    heading: str | None = None
    chunks: list[dict[str, str | None]] = []
    buffer = ""

    def flush() -> None:
        nonlocal buffer
        if buffer.strip():
            chunks.append({"heading": heading, "content": buffer.strip()})
        buffer = ""

    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        first = block.splitlines()[0]
        if first.startswith("#"):
            flush()
            heading = first.lstrip("#").strip() or heading
            rest = "\n".join(block.splitlines()[1:]).strip()
            if not rest:
                continue
            block = rest

        for part in _split_long(block, size):
            if len(buffer) + len(part) + 2 > size and buffer:
                flush()
                if overlap and len(chunks) > 0:
                    tail = chunks[-1]["content"][-overlap:]
                    buffer = tail
            buffer = f"{buffer}\n\n{part}".strip() if buffer else part

    flush()
    return chunks


def token_count(text: str) -> int:
    try:
        import jieba

        return len([t for t in jieba.cut(text) if t.strip()])
    except Exception:
        return len(text) // 2


def search_tokens(text: str) -> str:
    try:
        import jieba

        return " ".join(t for t in jieba.cut_for_search(text) if t.strip())
    except Exception:
        return text


PARENT_MAX_CHARS = 2400


def _split_sections(text: str) -> list[str]:
    """按 Markdown 标题粗略分段；每段包含标题行本身。"""
    sections: list[str] = []
    current: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        if block.splitlines()[0].startswith("#") and current:
            sections.append("\n\n".join(current))
            current = [block]
        else:
            current.append(block)
    if current:
        sections.append("\n\n".join(current))
    return sections or ([text.strip()] if text.strip() else [])


def chunk_text_with_parents(
    text: str,
    size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
    parent_max_chars: int = PARENT_MAX_CHARS,
) -> list[dict[str, object]]:
    """父子切片：child 用于检索，parent 是所在小节原文，用于 small-to-big 上下文扩展。

    返回的 child dict 额外带 `parent: {key, heading, content}`。
    """
    result: list[dict[str, object]] = []
    for section_index, section in enumerate(_split_sections(text)):
        # 小节过长时再按段落拆成多个 parent，避免 parent 无上限膨胀
        parent_blocks: list[str] = []
        buffer = ""
        for block in re.split(r"\n\s*\n", section):
            block = block.strip()
            if not block:
                continue
            if buffer and len(buffer) + len(block) + 2 > parent_max_chars:
                parent_blocks.append(buffer)
                buffer = block
            else:
                buffer = f"{buffer}\n\n{block}".strip() if buffer else block
        if buffer:
            parent_blocks.append(buffer)
        for parent_index, parent_text in enumerate(parent_blocks):
            parent_text = parent_text[:parent_max_chars].strip()
            if not parent_text:
                continue
            first_line = parent_text.splitlines()[0]
            parent_heading = first_line.lstrip("#").strip() if first_line.startswith("#") else None
            parent_key = f"{section_index}-{parent_index}"
            for child in chunk_text(parent_text, size=size, overlap=overlap):
                item: dict[str, object] = dict(child)
                item["parent"] = {
                    "key": parent_key,
                    "heading": parent_heading,
                    "content": parent_text,
                }
                result.append(item)
    return result
