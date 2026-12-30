"""Unit tests for number extraction, Markdown/DOCX parsers, and tabular data loader."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor
from openpyxl import Workbook

from reviewer0.extractors.numbers import extract_numeric_claims, parse_cell_number
from reviewer0.parsers import parse_document
from reviewer0.parsers.data_loader import load_data_sources
from reviewer0.parsers.markdown_parser import parse_markdown_text


def test_parse_cell_number_variants() -> None:
    p1 = parse_cell_number("12.34%**")
    assert p1 is not None
    assert p1.value == Decimal("12.34")
    assert p1.is_percent is True
    assert p1.stars == 2
    assert p1.decimals == 2

    p2 = parse_cell_number("−1,234.5")
    assert p2 is not None
    assert p2.value == Decimal("-1234.5")
    assert p2.decimals == 1

    p3 = parse_cell_number("(0.045)")
    assert p3 is not None
    assert p3.is_parenthesized is True
    assert p3.value == Decimal("0.045")

    p4 = parse_cell_number("< 0.001***")
    assert p4 is not None
    assert p4.is_inequality is True
    assert p4.stars == 3

    assert parse_cell_number("N/A") is None
    assert parse_cell_number("—") is None


def test_extract_numeric_claims_masks_noise() -> None:
    text = (
        "In 2024 (see Table 2 and Section 4.2 [12]), revenue rose by 15.3% to 120.5万元 "
        "on 2024-12-31, while code `x = 999` is ignored."
    )
    claims = extract_numeric_claims(text)
    values = [c.value for c in claims]
    assert Decimal("15.3") in values
    assert Decimal("120.5") in values
    assert Decimal("2024") not in values
    assert Decimal("12") not in values
    assert Decimal("999") not in values


def test_markdown_parser_tables_captions_notes_and_refs() -> None:
    md = """# 1. Introduction

See Table 1 below.

Table 1. Summary Metrics
| Metric | Value |
| --- | --- |
| Mean | 10.5 |
| Std | 2.1 |

Note: * p < 0.05, ** p < 0.01.

```python
# TBD inside code block must be marked code
x = 1
```

## References

[1] Smith, J. (2024). Deterministic Auditing. DOI: 10.1000/xyz123.
"""
    doc = parse_markdown_text(md)
    assert doc.doc_type == "markdown"
    assert len(doc.tables) == 1
    assert doc.tables[0].table_id == "1"
    assert doc.tables[0].note is not None and "p < 0.05" in doc.tables[0].note
    assert any(p.is_code_block for p in doc.paragraphs)
    assert len(doc.references) == 1
    assert doc.references[0].doi == "10.1000/xyz123"
    assert doc.references[0].year == 2024


def test_docx_parser_ooxml_styles_and_tables(tmp_path: Path) -> None:
    p = tmp_path / "sample.docx"
    doc = Document()
    doc.add_heading("1. 实证结果", level=1)
    para = doc.add_paragraph("正常正文，")
    blue_run = para.add_run("残留草稿蓝字")
    blue_run.font.color.rgb = RGBColor(0x1F, 0x38, 0x64)

    doc.add_paragraph("表 1 业绩汇总")
    tbl = doc.add_table(rows=3, cols=2)
    tbl.rows[0].cells[0].text = "项目"
    tbl.rows[0].cells[1].text = "金额"
    tbl.rows[1].cells[0].text = "A"
    tbl.rows[1].cells[1].text = "10"
    tbl.rows[2].cells[0].text = "合计"
    tbl.rows[2].cells[1].text = "10"

    # Add shading and vertical border to cell (0,0) via OOXML
    tc_pr = tbl.rows[0].cells[0]._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "D9E2F3")
    tc_pr.append(shd)
    tc_borders = OxmlElement("w:tcBorders")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    tc_borders.append(left)
    tc_pr.append(tc_borders)

    doc.add_paragraph("注：数据来源 Wind。")
    doc.save(str(p))

    ir = parse_document(p)
    assert ir.doc_type == "docx"
    assert ir.language_hint in {"zh", "mixed"}
    assert len(ir.tables) == 1
    assert ir.tables[0].table_id == "1"
    assert ir.tables[0].note is not None and "Wind" in ir.tables[0].note
    assert ir.tables[0].style_meta.shaded_cells >= 1
    assert ir.tables[0].style_meta.has_vertical_borders is True
    assert any(
        r.font_color == "1F3864"
        for para_ir in ir.paragraphs
        for r in para_ir.runs_meta
    )


def test_data_loader_csv_xlsx_json(tmp_path: Path) -> None:
    csv_path = tmp_path / "m.csv"
    csv_path.write_text("name,val\nA,10\nB,20\nC,30\n", encoding="utf-8")

    xlsx_path = tmp_path / "m.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Metrics"
    ws.append(["name", "score"])
    ws.append(["X", 1.5])
    ws.append(["Y", 2.5])
    wb.save(str(xlsx_path))

    json_path = tmp_path / "m.json"
    json_path.write_text(json.dumps([{"k": "a", "v": 4}, {"k": "b", "v": 6}]), encoding="utf-8")

    sources = load_data_sources([csv_path, xlsx_path, json_path])
    assert len(sources) == 3
    assert sources[0].numeric_columns["val"].mean == Decimal("20")
    assert sources[0].numeric_columns["val"].total == Decimal("60")
    assert sources[1].sheet_name == "Metrics"
    assert sources[1].numeric_columns["score"].mean == Decimal("2")
    assert sources[2].numeric_columns["v"].median == Decimal("5")
