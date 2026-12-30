"""Positive (faulty) and negative (clean edge-case) unit tests for STYLE-001 .. STYLE-005."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor

from reviewer0.engines.base import run_audit
from reviewer0.engines.hygiene import HygieneEngine
from reviewer0.parsers import parse_document
from reviewer0.parsers.markdown_parser import parse_markdown_text


def test_style001_detects_draft_color_highlight_and_tracked_changes(tmp_path: Path) -> None:
    p = tmp_path / "draft.docx"
    doc = Document()
    h = doc.add_heading("1. Introduction", level=1)
    # Heading colored blue should be EXEMPT
    h.runs[0].font.color.rgb = RGBColor(0x1F, 0x38, 0x64)

    body = doc.add_paragraph("Clean body text. ")
    bad_run = body.add_run("Leftover draft red note.")
    bad_run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)

    hl_p = doc.add_paragraph("Check highlight: ")
    hl_run = hl_p.add_run("Highlighted draft phrase")
    hl_run.font.highlight_color = WD_COLOR_INDEX.YELLOW

    # Inject a real <w:ins> tracked change into XML
    tc_p = doc.add_paragraph("Before ")
    ins = OxmlElement("w:ins")
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "inserted tracked text"
    r.append(t)
    ins.append(r)
    tc_p._p.append(ins)

    doc.save(str(p))

    ir = parse_document(p)
    findings = [f for f in run_audit(ir, engines=[HygieneEngine()]).findings if f.rule_id == "STYLE-001"]
    titles = {f.title for f in findings}
    assert "Unaccepted Word tracked changes detected" in titles
    assert "Residual draft highlight / background shading" in titles
    assert "Residual colored draft text in body paragraph" in titles
    # Heading blue color must NOT be flagged
    assert all(f.location.paragraph_index != 0 for f in findings)


def test_style002_profile_aware_academic_vs_business(tmp_path: Path) -> None:
    p = tmp_path / "table_style.docx"
    doc = Document()
    doc.add_paragraph("Table 1. Quarterly Summary")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.rows[0].cells[0].text = "Item"
    tbl.rows[0].cells[1].text = "Value"
    tbl.rows[1].cells[0].text = "Rev"
    tbl.rows[1].cells[1].text = "100"

    tc_pr = tbl.rows[0].cells[0]._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "D9E2F3")
    tc_pr.append(shd)
    doc.save(str(p))

    ir = parse_document(p)
    biz_findings = [
        f
        for f in run_audit(ir, profile="business", engines=[HygieneEngine()]).findings
        if f.rule_id == "STYLE-002"
    ]
    acad_findings = [
        f
        for f in run_audit(ir, profile="academic", engines=[HygieneEngine()]).findings
        if f.rule_id == "STYLE-002"
    ]
    assert biz_findings == []
    assert len(acad_findings) == 1


def test_style003_placeholders_detected_and_code_blocks_exempt() -> None:
    md = """# Draft

This metric is TBD and needs update.

这里还有一处待补充。

Error! Reference source not found.

```python
# TODO: inside code block must be ignored
x = "TBD"
```
"""
    doc = parse_markdown_text(md)
    findings = [f for f in run_audit(doc, engines=[HygieneEngine()]).findings if f.rule_id == "STYLE-003"]
    assert len(findings) == 3


def test_style004_heading_skip_and_duplicate_section_id() -> None:
    md = """# 1. Overview

### 1.1 Skipped Level Two

## 2.1 Method

## 2.1 Duplicate Method
"""
    doc = parse_markdown_text(md)
    findings = [f for f in run_audit(doc, engines=[HygieneEngine()]).findings if f.rule_id == "STYLE-004"]
    assert len(findings) == 2


def test_style005_brackets_and_mixed_punctuation_with_clean_exemptions() -> None:
    md = """# 1. 正文测试

这里有未闭合括号（请检查这里。

这是一个中英文标点混用,应该用中文逗号。

1) 正常的列表项不该误报括号，且 2024.12 与 https://example.com/a,b 也不该误报。
"""
    doc = parse_markdown_text(md)
    findings = [f for f in run_audit(doc, engines=[HygieneEngine()]).findings if f.rule_id == "STYLE-005"]
    assert len(findings) == 2
    assert all(f.location.paragraph_index != 3 for f in findings)
