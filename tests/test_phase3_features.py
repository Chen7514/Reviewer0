"""Tests for v0.2.0 Phase 3: config, ignore comments, MATH-008, RECON-008, and SARIF 2.1.0."""

from __future__ import annotations

import json
from pathlib import Path

from reviewer0.cli import main
from reviewer0.config import load_project_config
from reviewer0.engines.base import run_audit
from reviewer0.parsers.latex_parser import parse_latex_text
from reviewer0.parsers.markdown_parser import parse_markdown_text
from reviewer0.reporters.sarif_reporter import render_sarif


def test_project_config_toml_and_pyproject(tmp_path: Path) -> None:
    cfg = tmp_path / ".reviewer0.toml"
    cfg.write_text(
        'profile = "academic"\nlang = "zh"\nstrict = true\ndisable = ["MATH-006", "cite-005"]\n',
        encoding="utf-8",
    )
    sub = tmp_path / "drafts"
    sub.mkdir()
    loaded = load_project_config(sub / "paper.md")
    assert loaded.profile == "academic"
    assert loaded.lang == "zh"
    assert loaded.strict is True
    assert loaded.disabled_rules == {"MATH-006", "CITE-005"}

    py_dir = tmp_path / "py_proj"
    py_dir.mkdir()
    (py_dir / "pyproject.toml").write_text(
        '[tool.reviewer0]\ndisable = ["STYLE-005"]\nprofile = "business"\n',
        encoding="utf-8",
    )
    loaded_py = load_project_config(py_dir / "report.md")
    assert loaded_py.profile == "business"
    assert loaded_py.disabled_rules == {"STYLE-005"}


def test_inline_ignore_markdown_and_latex() -> None:
    md = "<!-- r0-ignore: STYLE-003 -->\n\n# Draft\n\nThis paragraph has TBD inside.\n"
    doc_md = parse_markdown_text(md)
    report_md = run_audit(doc_md)
    assert [f for f in report_md.findings if f.rule_id == "STYLE-003"] == []

    tex = "% r0-ignore: STYLE-003\n\\section{Draft}\nStill TBD here.\n"
    doc_tex = parse_latex_text(tex)
    report_tex = run_audit(doc_tex)
    assert [f for f in report_tex.findings if f.rule_id == "STYLE-003"] == []


def test_math008_confidence_intervals() -> None:
    md_bad = """# Results

The effect is 0.48 (95% CI [0.51, 0.58]) and another check gives 95% CI [0.62, 0.54].
Valid negative interval: -0.50 (95% CI [-0.80, -0.20]).

Table 1: CI Table
| Model | AUC |
| --- | --- |
| RF | 0.45 [0.50, 0.60] |
| Ridge | 0.55 [0.50, 0.60] |
"""
    doc = parse_markdown_text(md_bad)
    findings = [f for f in run_audit(doc).findings if f.rule_id == "MATH-008"]
    # 1: 0.48 outside [0.51, 0.58]; 2: inverted [0.62, 0.54]; 3: 0.45 outside [0.50, 0.60]
    assert len(findings) == 3
    titles = " | ".join(f.title for f in findings)
    assert "Inverted" in titles
    assert "outside" in titles


def test_recon008_abstract_vs_body_drift_and_clean_control() -> None:
    md_drift = """# Abstract

Our best model achieves AUC = 0.542 and RMSE = 0.120 on the test set.

# Results

In out-of-sample evaluation, the model achieves AUC = 0.518 and RMSE = 0.120.
"""
    doc = parse_markdown_text(md_drift)
    findings = [f for f in run_audit(doc).findings if f.rule_id == "RECON-008"]
    assert len(findings) == 1
    assert findings[0].evidence["metric"] == "auc"
    assert findings[0].evidence["observed"] == "0.542"
    assert findings[0].evidence["expected"] == "0.518"

    # Negative control: multiple models in body -> must NOT trigger RECON-008
    md_multi = """# Abstract

Our top model reaches AUC = 0.542.

# Results

OLS achieves AUC = 0.510 while XGBoost reaches AUC = 0.542.
"""
    assert [f for f in run_audit(parse_markdown_text(md_multi)).findings if f.rule_id == "RECON-008"] == []


def test_sarif_reporter_and_cli_disable_flag(tmp_path: Path) -> None:
    md_path = tmp_path / "draft.md"
    md_path.write_text("# Draft\n\nSection note with TBD.\n", encoding="utf-8")
    sarif_path = tmp_path / "report.sarif"

    code_err = main(["audit", str(md_path), "--sarif", str(sarif_path), "--no-color"])
    assert code_err == 2
    data = json.loads(sarif_path.read_text(encoding="utf-8"))
    assert data["version"] == "2.1.0"
    assert data["runs"][0]["tool"]["driver"]["name"] == "Reviewer0"
    assert len(data["runs"][0]["tool"]["driver"]["rules"]) == 27
    assert any(r["ruleId"] == "STYLE-003" and r["level"] == "error" for r in data["runs"][0]["results"])

    # Disabling STYLE-003 turns exit code clean (0)
    code_ok = main(["audit", str(md_path), "--disable", "STYLE-003", "--no-color"])
    assert code_ok == 0

    # Direct render_sarif check
    raw_sarif = json.loads(render_sarif(run_audit(parse_markdown_text("# Clean\n\nAll good.\n"))))
    assert raw_sarif["runs"][0]["results"] == []
