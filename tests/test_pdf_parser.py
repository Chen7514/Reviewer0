"""Tests for native PDF (.pdf) parser, anti-noise heuristics, and optional dependency guard."""

from __future__ import annotations

import builtins
from pathlib import Path

import pytest

from reviewer0.engines.base import run_audit
from reviewer0.parsers import parse_document
from reviewer0.parsers.pdf_parser import PdfPageData, build_document_from_pdf_pages, parse_pdf


def _make_minimal_pdf(path: Path, lines: list[str], table: list[list[str]] | None = None) -> None:
    """Create a valid minimal PDF-1.4 binary using pure Python (no external writer lib)."""
    content_ops: list[str] = ["BT", "/F1 12 Tf"]
    y = 760
    for ln in lines:
        safe = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        content_ops.append(f"1 0 0 1 50 {y} Tm ({safe}) Tj")
        y -= 20
    content_ops.append("ET")

    if table:
        # Draw ruled grid + cell text
        col_w = 120
        row_h = 24
        x0 = 50
        y_top = y - 16
        n_rows = len(table)
        n_cols = len(table[0])
        x_end = x0 + n_cols * col_w
        y_bot = y_top - n_rows * row_h

        content_ops.append("0.5 w")
        for r in range(n_rows + 1):
            yr = y_top - r * row_h
            content_ops.append(f"{x0} {yr} m {x_end} {yr} l S")
        for c in range(n_cols + 1):
            xc = x0 + c * col_w
            content_ops.append(f"{xc} {y_top} m {xc} {y_bot} l S")

        content_ops.append("BT /F1 11 Tf")
        for r_i, row in enumerate(table):
            yr = y_top - r_i * row_h - 16
            for c_i, val in enumerate(row):
                xc = x0 + c_i * col_w + 6
                safe = val.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                content_ops.append(f"1 0 0 1 {xc} {yr} Tm ({safe}) Tj")
        content_ops.append("ET")

    stream_bytes = "\n".join(content_ops).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
        + stream_bytes
        + b"\nendstream\nendobj\n",
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(buf))


def test_pdf_missing_dependency_error_message(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_pdf = tmp_path / "dummy.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n")
    real_import = builtins.__import__

    def _blocked_import(name, *args, **kwargs):
        if name == "pdfplumber":
            raise ImportError("No module named 'pdfplumber'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked_import)
    with pytest.raises(ValueError, match=r'reviewer0\[pdf\]'):
        parse_pdf(fake_pdf)


def test_pdf_headers_footers_dehyphenation_and_multipage_table_stitching() -> None:
    pages = [
        PdfPageData(
            page_number=1,
            lines=[
                "Journal of Empirical Testing — 2026",
                "1 Introduction",
                "This model improves predic-",
                "tion accuracy across all quarters. See Table 1 for totals.",
                "Table 1: Revenue Summary",
                "Page 1",
            ],
            tables=[
                [
                    ["Segment", "Revenue"],
                    ["North", "100"],
                    ["South", "200"],
                ]
            ],
        ),
        PdfPageData(
            page_number=2,
            lines=[
                "Journal of Empirical Testing — 2026",
                "Table 1 (continued): Revenue Summary",
                "Page 2",
            ],
            tables=[
                [
                    ["Segment", "Revenue"],
                    ["East", "300"],
                    ["Total", "650"],  # Wrong! 100+200+300 = 600
                ]
            ],
        ),
        PdfPageData(
            page_number=3,
            lines=[
                "Journal of Empirical Testing — 2026",
                "References",
                "Smith, J. (2024). Deterministic Auditing of",
                "Empirical Reports. Journal of Testing.",
                "Page 3",
            ],
        ),
    ]
    doc = build_document_from_pdf_pages(pages, source_path="sample.pdf")
    assert doc.doc_type == "pdf"
    assert doc.metadata["pdf_pages"] == 3
    # De-hyphenated text preserved & running header/footer/page numbers stripped
    body_text = "\n".join(p.text for p in doc.paragraphs)
    assert "prediction accuracy" in body_text
    assert "Journal of Empirical Testing" not in body_text
    assert "Page 1" not in body_text
    # Stitched multi-page table should be 1 single table with 4 body rows
    assert len(doc.tables) == 1
    assert len(doc.tables[0].rows) == 4
    # Multi-line wrapped bibliography entry reassembled cleanly
    assert len(doc.references) == 1
    assert doc.references[0].year == 2024
    assert "Empirical Reports" in doc.references[0].raw_text

    report = run_audit(doc, profile="academic")
    assert any(f.rule_id == "MATH-001" for f in report.findings)


def test_pdf_end_to_end_real_pdfplumber(tmp_path: Path) -> None:
    pytest.importorskip("pdfplumber")
    pdf_path = tmp_path / "sample.pdf"
    _make_minimal_pdf(
        pdf_path,
        lines=[
            "1 Results",
            "See Table 1 and Table 9 for details. TBD.",
            "Table 1: Model Revenue",
        ],
        table=[
            ["Item", "Amount"],
            ["Alpha", "100"],
            ["Beta", "150"],
            ["Total", "300"],
        ],
    )
    doc = parse_document(pdf_path)
    assert doc.doc_type == "pdf"
    assert len(doc.tables) == 1
    report = run_audit(doc, profile="academic")
    ids = {f.rule_id for f in report.findings}
    assert "MATH-001" in ids   # 100 + 150 != 300
    assert "CITE-001" in ids   # Table 9 missing
    assert "STYLE-003" in ids  # TBD
