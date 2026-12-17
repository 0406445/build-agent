"""P2 解析回归：DOCX 标题 / XLSX / PPTX / HTML。"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "apps" / "api") not in sys.path:
    sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.services.parsing import parse_file  # noqa: E402


def test_docx_restores_headings_and_tables():
    from docx import Document

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "doc.docx"
        document = Document()
        document.add_heading("退款政策", level=1)
        document.add_paragraph("退款 3 个工作日到账。")
        document.add_heading("退货条件", level=2)
        document.add_paragraph("签收后 7 天内可退货。")
        table = document.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = "渠道"
        table.rows[0].cells[1].text = "时效"
        document.save(str(path))

        text, meta = parse_file(path)
        assert "# 退款政策" in text
        assert "## 退货条件" in text
        assert "| 渠道 | 时效 |" in text
        assert meta["tables"] == 1


def test_xlsx_to_markdown():
    from openpyxl import Workbook

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "orders.xlsx"
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Orders"
        sheet.append(["PO", "Qty"])
        sheet.append(["PO-1", 10])
        workbook.save(str(path))

        text, meta = parse_file(path)
        assert "## Orders" in text
        assert "| PO | Qty |" in text
        assert "| PO-1 | 10 |" in text
        assert meta["sheets"] == 1


def test_pptx_slides_and_tables():
    from pptx import Presentation
    from pptx.util import Inches

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "deck.pptx"
        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        slide.shapes.title.text = "退款流程"
        slide.placeholders[1].text = "审核通过后 3 天到账"
        slide2 = presentation.slides.add_slide(presentation.slide_layouts[5])
        slide2.shapes.title.text = "时效"
        table = slide2.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(1)).table
        table.cell(0, 0).text = "渠道"
        table.cell(0, 1).text = "时效"
        table.cell(1, 0).text = "微信"
        table.cell(1, 1).text = "当天"
        presentation.save(str(path))

        text, meta = parse_file(path)
        assert "## Slide 1" in text
        assert "退款流程" in text
        assert "| 微信 | 当天 |" in text
        assert meta["slides"] == 2


def test_html_to_markdown():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.html"
        path.write_text(
            "<html><head><style>.x{}</style><script>alert(1)</script></head>"
            "<body><h1>退款政策</h1><p>3 个工作日到账。</p><ul><li>支付宝</li></ul>"
            "<table><tr><th>渠道</th><th>时效</th></tr><tr><td>微信</td><td>当天</td></tr></table></body></html>",
            encoding="utf-8",
        )
        text, meta = parse_file(path)
        assert "# 退款政策" in text
        assert "3 个工作日到账" in text
        assert "- 支付宝" in text
        assert "微信" in text and "当天" in text
        assert "alert(1)" not in text
        assert meta["format"] == "html"
