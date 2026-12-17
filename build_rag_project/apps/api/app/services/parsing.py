"""文档解析：md/txt/pdf/docx。

PDF：pymupdf 按页取文本块（阅读顺序）→ pdfplumber 表格转 Markdown → 扫描页可选 OCR；
DOCX：段落 + 表格（保持文档顺序）；MD/TXT：纯文本解码。

统一返回 `(text, meta)`，meta 至少包含 `language`；PDF 额外含 `pages / tables / ocr_used`。
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from app.core.errors import AppError
from app.services import ocr
from app.services.tables import (
    ExtractedTable,
    extract_pdf_tables,
    rows_to_markdown,
    table_bboxes,
    tables_to_markdown,
)

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_LATIN_RE = re.compile(r"[A-Za-z]")

# 页面可提取字符少于此值时视为扫描页，尝试 OCR
_OCR_MIN_CHARS = 30
_OCR_DPI = 200


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def detect_language(text: str) -> str:
    """按中英字符比例粗判：zh / en / mixed（无字母汉字时为 unknown）。"""
    cjk = len(_CJK_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    total = cjk + latin
    if total == 0:
        return "unknown"
    share = cjk / total
    if share >= 0.6:
        return "zh"
    if share <= 0.1:
        return "en"
    return "mixed"


def parse_file(path: Path) -> tuple[str, dict]:
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix in {".md", ".markdown", ".txt"}:
        text = _read_text(path)
        return text, {"pages": None, "language": detect_language(text)}

    if suffix not in {".pdf", ".docx", ".xlsx", ".pptx", ".html", ".htm"}:
        raise AppError("UNSUPPORTED_FILE", f"unsupported file type: {suffix}", status_code=400)

    if not path.is_file():
        raise AppError(
            "PARSE_FAILED",
            f"file not found: {path}",
            status_code=422,
            details={"path": str(path)},
        )

    try:
        if suffix == ".pdf":
            text, meta = _parse_pdf(path)
        elif suffix == ".docx":
            text, meta = _parse_docx(path)
        elif suffix == ".xlsx":
            text, meta = _parse_xlsx(path)
        elif suffix == ".pptx":
            text, meta = _parse_pptx(path)
        else:
            text, meta = _parse_html(path)
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            "PARSE_FAILED",
            f"failed to parse {path.name}: {type(exc).__name__}: {exc}",
            status_code=422,
            details={"path": str(path), "suffix": suffix},
        ) from exc

    meta.setdefault("language", detect_language(text))
    return text, meta


# --------------------------------------------------------------------------- PDF


def _parse_pdf(path: Path) -> tuple[str, dict]:
    try:
        import pymupdf as fitz  # pymupdf >= 1.24.3
    except Exception:
        try:
            import fitz  # 老版本
        except Exception:
            return _parse_pdf_with_pypdf(path)

    try:
        document = fitz.open(str(path))
    except Exception as exc:
        raise AppError(
            "PARSE_FAILED",
            f"cannot open pdf {path.name}: {exc}",
            status_code=422,
            details={"path": str(path)},
        ) from exc

    with document:
        if document.needs_pass:
            raise AppError(
                "PARSE_FAILED",
                f"encrypted pdf is not supported: {path.name}",
                status_code=422,
                details={"path": str(path)},
            )

        pdf_tables = extract_pdf_tables(path)
        pages_text: list[str] = []
        table_count = 0
        ocr_pages: list[int] = []

        for page_index in range(document.page_count):
            page = document.load_page(page_index)
            page_tables: list[ExtractedTable] = pdf_tables.get(page_index, [])
            table_count += len(page_tables)

            text = _page_text(page, page_tables)
            if _needs_ocr(text):
                ocr_text = _ocr_page(page)
                if ocr_text:
                    ocr_pages.append(page_index + 1)
                    text = f"{text}\n\n{ocr_text}".strip() if text.strip() else ocr_text

            table_markdown = tables_to_markdown(page_tables)
            if table_markdown:
                text = f"{text}\n\n{table_markdown}".strip()
            pages_text.append(text)

        meta: dict[str, Any] = {
            "pages": document.page_count,
            "tables": table_count,
            "ocr_used": bool(ocr_pages),
            "language": detect_language("\n\n".join(pages_text)),
            "parser": "pymupdf",
        }
        if ocr_pages:
            meta["ocr_pages"] = ocr_pages
        return "\n\n".join(pages_text), meta


def _page_text(page: Any, page_tables: Iterable[ExtractedTable]) -> str:
    """按阅读顺序取文本块，跳过落在表格 bbox 内的块（表格稍后以 Markdown 补回）。"""
    try:
        blocks = page.get_text("blocks", sort=True) or []
    except TypeError:  # 老版本 pymupdf 不支持 sort 参数
        blocks = page.get_text("blocks") or []

    bboxes = table_bboxes(page_tables)
    parts: list[str] = []
    for block in blocks:
        if len(block) < 7 or block[6] != 0:  # 6=图片块
            continue
        text = str(block[4]).strip()
        if not text:
            continue
        if bboxes and _covered_by_table(block[:4], bboxes):
            continue
        parts.append(text)
    return "\n\n".join(parts)


def _covered_by_table(
    block_bbox: Iterable[float],
    table_bboxes: Iterable[tuple[float, float, float, float]],
    threshold: float = 0.5,
) -> bool:
    x0, y0, x1, y1 = (float(v) for v in block_bbox)
    area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    if area <= 0:
        return False
    for tx0, ty0, tx1, ty1 in table_bboxes:
        overlap_w = max(0.0, min(x1, tx1) - max(x0, tx0))
        overlap_h = max(0.0, min(y1, ty1) - max(y0, ty0))
        if overlap_w * overlap_h / area > threshold:
            return True
    return False


def _needs_ocr(text: str) -> bool:
    return len(text.strip()) < _OCR_MIN_CHARS


def _ocr_page(page: Any) -> str:
    """渲染页面后 OCR；依赖缺失 / 失败返回空串（调用方保留原文本）。"""
    if not ocr.is_available():
        return ""
    try:
        pixmap = page.get_pixmap(dpi=_OCR_DPI)
        image = pixmap.tobytes("png")
    except Exception:
        return ""
    try:
        return ocr.ocr_image(image)
    except Exception:
        return ""


def _parse_pdf_with_pypdf(path: Path) -> tuple[str, dict]:
    """pymupdf 不可用时的旧路径，保证解析不整体阻塞。"""
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        raise AppError(
            "PARSE_FAILED",
            f"encrypted pdf is not supported: {path.name}",
            status_code=422,
            details={"path": str(path)},
        )
    pages = [page.extract_text() or "" for page in reader.pages]
    text = "\n\n".join(pages)
    return text, {
        "pages": len(pages),
        "tables": 0,
        "ocr_used": False,
        "language": detect_language(text),
        "parser": "pypdf",
    }


# -------------------------------------------------------------------------- DOCX


def _parse_docx(path: Path) -> tuple[str, dict]:
    from docx import Document as DocxDocument
    from docx.table import Table as DocxTable
    from docx.text.paragraph import Paragraph as DocxParagraph

    document = DocxDocument(str(path))
    blocks: list[str] = []
    paragraphs = 0
    table_count = 0

    for block in _iter_docx_blocks(document):
        if isinstance(block, DocxParagraph):
            text = block.text.strip()
            if text:
                paragraphs += 1
                level = _docx_heading_level(block)
                blocks.append(f"{'#' * level} {text}" if level else text)
        elif isinstance(block, DocxTable):
            rows = [[cell.text for cell in row.cells] for row in block.rows]
            markdown = rows_to_markdown(rows)
            if markdown:
                table_count += 1
                blocks.append(markdown)

    text = "\n\n".join(blocks)
    return text, {
        "pages": None,
        "paragraphs": paragraphs,
        "tables": table_count,
        "language": detect_language(text),
    }


def _iter_docx_blocks(document: Any) -> Iterable[Any]:
    """按 body 中的实际顺序产出 Paragraph / Table（python-docx 原生顺序）。"""
    from docx.oxml.ns import qn
    from docx.table import Table as DocxTable
    from docx.text.paragraph import Paragraph as DocxParagraph

    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield DocxParagraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield DocxTable(child, document)


def _docx_heading_level(paragraph: Any) -> int:
    """按段落样式还原 Markdown 标题（Heading 1..6 / Title / Subtitle）。"""
    try:
        style = (paragraph.style.name if paragraph.style else "") or ""
    except Exception:
        style = ""
    match = re.search(r"heading\s*(\d+)", style, re.I)
    if match:
        return max(1, min(6, int(match.group(1))))
    lowered = style.strip().lower()
    if lowered == "title":
        return 1
    if lowered == "subtitle":
        return 2
    return 0


def _parse_xlsx(path: Path) -> tuple[str, dict]:
    """XLSX：每个 sheet 转 Markdown 表格（只读、限制行数）。"""
    from openpyxl import load_workbook

    workbook = load_workbook(filename=str(path), read_only=True, data_only=True)
    blocks: list[str] = []
    sheets = 0
    rows_total = 0
    try:
        for sheet in workbook.worksheets[:100]:
            sheets += 1
            blocks.append(f"## {sheet.title}")
            rows: list[list[str]] = []
            for index, row in enumerate(sheet.iter_rows(values_only=True)):
                if index >= 5000:
                    break
                cells = ["" if cell is None else str(cell) for cell in row]
                if any(cell.strip() for cell in cells):
                    rows.append(cells)
            if rows:
                rows_total += len(rows)
                blocks.append(rows_to_markdown(rows[:2000]))
    finally:
        try:
            workbook.close()
        except Exception:
            pass
    text = "\n\n".join(blocks).strip()
    return text, {
        "pages": None,
        "sheets": sheets,
        "rows": rows_total,
        "language": detect_language(text),
    }


def _parse_pptx(path: Path) -> tuple[str, dict]:
    """PPTX：按页提取标题/正文/表格。"""
    from pptx import Presentation

    presentation = Presentation(str(path))
    blocks: list[str] = []
    slides = 0
    table_count = 0
    for index, slide in enumerate(presentation.slides, start=1):
        slides += 1
        slide_lines = [f"## Slide {index}"]
        title = slide.shapes.title
        if title is not None and getattr(title, "text", "").strip():
            slide_lines.append(f"# {title.text.strip()}")
        for shape in slide.shapes:
            if getattr(shape, "has_table", False):
                rows = [[cell.text for cell in row.cells] for row in shape.table.rows]
                markdown = rows_to_markdown(rows)
                if markdown:
                    table_count += 1
                    slide_lines.append(markdown)
                continue
            if getattr(shape, "has_text_frame", False):
                text = (shape.text or "").strip()
                if text and (title is None or shape.shape_id != title.shape_id):
                    slide_lines.append(text)
        blocks.append("\n\n".join(slide_lines))
    text = "\n\n".join(blocks).strip()
    return text, {
        "pages": slides,
        "slides": slides,
        "tables": table_count,
        "language": detect_language(text),
    }


class _HTMLToMarkdown(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0
        self._heading = 0
        self._list_item = False
        self._table_cell = False
        self._row: list[str] = []
        self._cell_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "noscript", "svg"):
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._heading = int(tag[1])
            self.parts.append("\n\n" + "#" * self._heading + " ")
        elif tag in ("p", "div", "section", "article", "header", "footer", "blockquote"):
            self.parts.append("\n\n")
        elif tag == "br":
            self.parts.append("\n")
        elif tag == "li":
            self._list_item = True
            self.parts.append("\n- ")
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._table_cell = True
            self._cell_buf = []
        elif tag == "table":
            self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "noscript", "svg"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._heading = 0
            self.parts.append("\n\n")
        elif tag in ("p", "div", "section", "article", "header", "footer", "blockquote"):
            self.parts.append("\n\n")
        elif tag == "li":
            self._list_item = False
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self._table_cell = False
            self._row.append(" ".join("".join(self._cell_buf).split()))
        elif tag == "tr":
            if self._row:
                self.parts.append("| " + " | ".join(self._row) + " |\n")
            self._row = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._table_cell:
            self._cell_buf.append(data)
        else:
            self.parts.append(data)


def _parse_html(path: Path) -> tuple[str, dict]:
    raw = _read_text(path)
    parser = _HTMLToMarkdown()
    try:
        parser.feed(raw)
        parser.close()
        text = "".join(parser.parts)
    except Exception:
        text = re.sub(r"<[^>]+>", " ", raw)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, {"pages": None, "language": detect_language(text), "format": "html"}
