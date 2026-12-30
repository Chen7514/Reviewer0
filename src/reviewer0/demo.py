"""Generate a realistic sample manuscript + CSV dataset and run a demo Reviewer0 audit."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor

from reviewer0.engines.base import run_audit
from reviewer0.models import AuditReport
from reviewer0.parsers import parse_document
from reviewer0.parsers.data_loader import load_data_sources
from reviewer0.reporters import render_html, render_json, render_markdown


def create_demo_files(out_dir: str | Path) -> tuple[Path, Path]:
    """Create sample_report.docx and sample_metrics.csv with realistic planted draft defects."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    csv_path = target_dir / "sample_metrics.csv"
    csv_path.write_text(
        "Model,RMSE,MAE,Accuracy\n"
        "OLS,0.145,0.112,0.785\n"
        "RF,0.121,0.094,0.852\n"
        "LSTM,0.132,0.101,0.834\n",
        encoding="utf-8",
    )

    docx_path = target_dir / "sample_report.docx"
    doc = Document()
    doc.add_heading("Out-of-Sample Return Forecasting: Pre-Submission Draft", level=1)

    doc.add_heading("1. Abstract", level=2)
    doc.add_paragraph(
        "This study evaluates linear and nonlinear forecasting models over N = 701 trading days. "
        "Prior literature [1, 3] highlights the challenge of regime shifts in equity returns."
    )

    doc.add_heading("2. Empirical Results", level=2)
    doc.add_paragraph(
        "As shown in Table 1, Random Forest (RF) achieved an out-of-sample RMSE of 0.121 and "
        "Accuracy of 0.852%. Operating margin improved, while North credit spread widened to 2.5% "
        "versus the baseline in Table 2. Detailed robustness checks appear in Table 4."
    )

    p_draft = doc.add_paragraph("Co-author note: ")
    red_run = p_draft.add_run("double-check LSTM tuning logs before sending to Reviewer 2!")
    red_run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    hl_run = p_draft.add_run(" TBD")
    hl_run.font.highlight_color = WD_COLOR_INDEX.YELLOW

    # Table 1: Model Performance (RF RMSE conflicts with CSV; non-three-line shading + border)
    doc.add_paragraph("Table 1. Out-of-Sample Model Performance")
    t1 = doc.add_table(rows=4, cols=4)
    t1_data = [
        ["Model", "RMSE", "MAE", "Accuracy"],
        ["OLS", "0.145", "0.112", "78.5%"],
        ["RF", "0.159", "0.094", "85.2%"],
        ["LSTM", "0.132", "0.101", "83.4%"],
    ]
    for r_idx, row_vals in enumerate(t1_data):
        for c_idx, val in enumerate(row_vals):
            t1.rows[r_idx].cells[c_idx].text = val
    for cell in t1.rows[0].cells:
        tc_pr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:fill"), "D9E2F3")
        tc_pr.append(shd)
    tc_pr0 = t1.rows[0].cells[0]._tc.get_or_add_tcPr()
    tc_b = OxmlElement("w:tcBorders")
    left_b = OxmlElement("w:left")
    left_b.set(qn("w:val"), "single")
    tc_b.append(left_b)
    tc_pr0.append(tc_b)
    doc.add_paragraph("Note: Metrics evaluated on the out-of-sample test window (N = 141).")

    # Table 2: Credit & Profit Changes (wrong Total + contradictory p-value stars + unit mismatch)
    doc.add_paragraph("Table 2. Regional Contribution and Significance")
    t2 = doc.add_table(rows=4, cols=4)
    t2_data = [
        ["Segment", "Revenue", "Spread (bps)", "p-value"],
        ["North", "120", "2.5", "0.082**"],
        ["South", "95", "1.8", "0.004***"],
        ["Total", "230", "4.3", "—"],
    ]
    for r_idx, row_vals in enumerate(t2_data):
        for c_idx, val in enumerate(row_vals):
            t2.rows[r_idx].cells[c_idx].text = val
    doc.add_paragraph("Note: * p < 0.10, ** p < 0.05, *** p < 0.01.")

    # References (missing [3], uncited [2])
    doc.add_heading("References", level=2)
    doc.add_paragraph(
        "[1] Smith, J., & Chen, L. (2024). Deterministic Verification for Quantitative Reports. "
        "Journal of Empirical Methods."
    )
    doc.add_paragraph(
        "[2] Lee, K. (2022). Uncited Baseline Study on Volatility Regimes. Review of Finance."
    )

    doc.save(str(docx_path))
    return docx_path, csv_path


def run_demo(
    out_dir: str | Path,
    *,
    generate_reports: bool = True,
    lang: str = "auto",
) -> tuple[Path, Path, AuditReport]:
    """Create demo inputs and optionally write HTML, JSON, and Markdown audit outputs."""
    docx_path, csv_path = create_demo_files(out_dir)
    document = parse_document(docx_path)
    sources = load_data_sources([csv_path])
    resolved_lang = lang if lang in {"auto", "en", "zh"} else "auto"
    report = run_audit(document, sources, profile="academic", lang=resolved_lang)  # type: ignore[arg-type]

    if generate_reports:
        target_dir = Path(out_dir)
        (target_dir / "sample_reviewer0_report.html").write_text(
            render_html(report), encoding="utf-8"
        )
        (target_dir / "sample_reviewer0_checklist.md").write_text(
            render_markdown(report), encoding="utf-8"
        )
        (target_dir / "sample_reviewer0_report.json").write_text(
            render_json(report), encoding="utf-8"
        )

    return docx_path, csv_path, report
