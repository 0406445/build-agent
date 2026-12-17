"""表格抽取与 Markdown 渲染（PDF / DOCX 共用）。

只做"把行列表变成 Markdown 表格"这一件事；表格检测能力缺失时由调用方降级，
这里不抛错以免阻塞整篇文档解析。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_WS_RE = re.compile(r"[ \t\u00a0]+")
_NEWLINE_RE = re.compile(r"[\r\n]+")


@dataclass
class ExtractedTable:
    """一页中的一个表格：规整后的单元格 + 原文位置（用于去重正文）。"""

    rows: list[list[str]] = field(default_factory=list)
    bbox: tuple[float, float, float, float] | None = None

    @property
    def empty(self) -> bool:
        return not self.rows


def _cell(value: Any) -> str:
    if value is None:
        return ""
    text = _NEWLINE_RE.sub(" ", str(value))
    text = _WS_RE.sub(" ", text).strip()
    # Markdown 单元格内不能出现裸竖线
    return text.replace("|", "\\|")


def normalize_rows(rows: Iterable[Sequence[Any]]) -> list[list[str]]:
    """清洗单元格、丢弃全空行、按最宽行列补齐。"""
    grid: list[list[str]] = []
    width = 0
    for row in rows:
        cells = [_cell(cell) for cell in row]
        if not any(cells):
            continue
        grid.append(cells)
        width = max(width, len(cells))
    if width == 0:
        return []
    for row in grid:
        row.extend([""] * (width - len(row)))
    return grid


def rows_to_markdown(rows: Iterable[Sequence[Any]]) -> str:
    """行列表 → GitHub 风格 Markdown 表格；首行作为表头。"""
    grid = normalize_rows(rows)
    if not grid:
        return ""
    width = len(grid[0])
    lines = [
        "| " + " | ".join(grid[0]) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    for row in grid[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def tables_to_markdown(tables: Iterable[ExtractedTable | Iterable[Sequence[Any]]]) -> str:
    """多个表格 → 用空行分隔的 Markdown 片段（空表格跳过）。"""
    blocks: list[str] = []
    for item in tables:
        rows = item.rows if isinstance(item, ExtractedTable) else list(item)
        markdown = rows_to_markdown(rows)
        if markdown:
            blocks.append(markdown)
    return "\n\n".join(blocks)


def table_bboxes(tables: Iterable[ExtractedTable]) -> list[tuple[float, float, float, float]]:
    return [item.bbox for item in tables if item.bbox and not item.empty]


def extract_pdf_tables(path: Path | str) -> dict[int, list[ExtractedTable]]:
    """用 pdfplumber 抽取每页表格；不可用或失败时返回空 dict（不抛错）。

    返回 {页索引(0-based): [ExtractedTable, ...]}。
    """
    try:
        import pdfplumber  # type: ignore[import-not-found]
    except Exception:
        return {}

    pages: dict[int, list[ExtractedTable]] = {}
    try:
        with pdfplumber.open(str(path)) as pdf:
            for index, page in enumerate(pdf.pages):
                try:
                    found = _find_page_tables(page)
                except Exception:
                    continue
                if found:
                    pages[index] = found
    except Exception:
        return {}
    return pages


def _find_page_tables(page: Any) -> list[ExtractedTable]:
    tables: list[ExtractedTable] = []
    finder = getattr(page, "find_tables", None)
    if callable(finder):
        for table in finder() or []:
            try:
                rows = table.extract() or []
            except Exception:
                continue
            bbox = getattr(table, "bbox", None)
            extracted = ExtractedTable(
                rows=normalize_rows(rows),
                bbox=tuple(bbox) if bbox and len(bbox) == 4 else None,
            )
            if not extracted.empty:
                tables.append(extracted)
        return tables

    # 老版本 pdfplumber 没有 find_tables（也就拿不到 bbox，正文里表格文字可能重复）
    for rows in page.extract_tables() or []:
        extracted = ExtractedTable(rows=normalize_rows(rows))
        if not extracted.empty:
            tables.append(extracted)
    return tables
