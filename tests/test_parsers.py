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


def test_caption_and_references_heading_edge_cases() -> None:
    from reviewer0.parsers import is_references_heading, match_figure_caption, match_table_caption

    assert is_references_heading("8. References") is True
    assert is_references_heading("7.2 参考文献") is True

    assert match_figure_caption("图 2  评估窗内实际收益与模型预测") == "2"
    assert match_figure_caption("图 2 将实际收益与 ARIMA 预测画在同一时间轴上，表现稳健。") is None
    assert match_figure_caption("图 4 展示缩尾特征主表下随机森林的特征重要性") is None
    assert match_table_caption("Table 1. Out-of-Sample Model Performance") == "1"
    assert match_table_caption("Table 1 reports out-of-sample RMSE across all models.") is None


def test_parse_reference_entry_prefers_paren_year_and_ignores_doi_or_range() -> None:
    from reviewer0.parsers import parse_reference_entry

    r_doi = parse_reference_entry(
        0,
        "Avramov, D., Cheng, S., & Metzker, L. (2023). Machine learning vs. economic restrictions. "
        "Management Science, 69(5), 2587–2619. https://doi.org/10.1287/mnsc.2022.4449",
    )
    assert r_doi.year == 2023
    assert r_doi.doi == "10.1287/mnsc.2022.4449"

    r_range = parse_reference_entry(
        1,
        "Sezer, O. B., Gudelek, M. U., & Ozbayoglu, A. M. (2020). Financial time series forecasting "
        "with deep learning: A systematic literature review 2005–2019. Applied Soft Computing, 90, 106181.",
    )
    assert r_range.year == 2020

    r_bare = parse_reference_entry(
        2,
        "Doe, J. Forecasting Models Survey. Journal of Testing, 2024, 10(2), 1–12. DOI: 10.1000/test.2021.99",
    )
    assert r_bare.year == 2024


def test_docx_ignores_instr_text_field_codes_and_long_captions(tmp_path: Path) -> None:
    from docx.oxml import OxmlElement

    from reviewer0.parsers import match_table_caption, parse_document

    p_path = tmp_path / "fields.docx"
    doc = Document()
    para = doc.add_paragraph("See ")
    r_instr = OxmlElement("w:r")
    instr = OxmlElement("w:instrText")
    instr.text = ' REF _Ref123456 \\h ADDIN ZOTERO_ITEM CSL_CITATION {"id":999} '
    r_instr.append(instr)
    para._p.append(r_instr)
    para.add_run("Table 1.")
    doc.save(str(p_path))

    ir = parse_document(p_path)
    assert ir.paragraphs[0].text == "See Table 1."
    assert "ZOTERO_ITEM" not in ir.paragraphs[0].text
    assert "_Ref123456" not in ir.paragraphs[0].text

    long_cap = (
        "Table 1. Out-of-Sample Return Forecasting Performance Across Machine Learning "
        "and Linear Models in the S&P 500 and CSI 300 Markets (2020-2026)"
    )
    assert len(long_cap) > 120
    assert match_table_caption(long_cap) == "1"


def test_multi_sentence_academic_captions_and_prose_guards() -> None:
    from reviewer0.parsers import match_figure_caption, match_table_caption

    cap_multi = (
        "Table 2: Test performance of the tuned models. Pooled AUC with 95% week-block bootstrap interval; "
        "Acc. = directional accuracy (%); LL = log loss; Gap = mean in-sample minus mean per-quarter test AUC. "
        "All numbers are averaged across 16 development quarters."
    )
    assert len(cap_multi) > 240
    assert match_table_caption(cap_multi) == "2"

    fig_multi = (
        "Figure 4: (a) In-sample vs. test AUC (means over the 16 development quarters): the horizontal "
        "distance to the diagonal is overfitting. (b) Validation AUC of the hyperparameters selected by Optuna."
    )
    assert match_figure_caption(fig_multi) == "4"

    # Prose sentences mentioning Table/Figure without separator must still be rejected
    assert match_table_caption("Table 1 lists every learner, the loss it minimises, and its hyperparameters.") is None
    assert match_table_caption("Table 2 and Figure 2 report results for the tuned models.") is None
    assert match_figure_caption("Figure 6 varies the rolling training window from 3 months to 4 years.") is None


def test_bottom_captioned_table_markdown() -> None:
    md = """# Results

See Table 1 for details.

| Metric | Value |
| --- | --- |
| Accuracy | 0.91 |

Table 1: Bottom-captioned model metrics.
"""
    doc = parse_markdown_text(md)
    assert len(doc.tables) == 1
    assert doc.tables[0].table_id == "1"
    assert doc.tables[0].caption == "Table 1: Bottom-captioned model metrics."


def test_parse_reference_natbib_prefix_year_suffix_and_initials() -> None:
    from reviewer0.parsers import parse_reference_entry

    r1 = parse_reference_entry(
        0,
        "Bell et al. (2026b) Sebastian Bell, Ali Kakhbod, Martin Lettau, and Abdolreza Nazemi. "
        "AlphaGlass: Interpretable characteristic-based portfolios. SSRN Working Paper, 2026b.",
    )
    assert r1.year == 2026
    assert r1.year_suffix == "b"
    assert r1.title_guess is not None
    assert "AlphaGlass" in r1.title_guess
    assert "Sebastian Bell" not in r1.title_guess

    r2 = parse_reference_entry(
        1,
        "Künsch (1989) Hans R. Künsch. The jackknife and the bootstrap for general stationary observations. "
        "Annals of Statistics, 17(3):1217–1241, 1989.",
    )
    assert r2.year == 1989
    assert r2.year_suffix is None
    assert r2.title_guess is not None
    assert "jackknife" in r2.title_guess.lower()
