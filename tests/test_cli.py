"""CLI integration tests for exit codes and output formats."""

from __future__ import annotations

import json
from pathlib import Path

from reviewer0.cli import main


def test_cli_clean_markdown_returns_zero(tmp_path: Path) -> None:
    md_path = tmp_path / "clean.md"
    md_path.write_text(
        "# 1. Clean Draft\n\nAll numbers are consistent.\n\n| Item | Value |\n| --- | --- |\n| A | 10 |\n| B | 20 |\n| Total | 30 |\n",
        encoding="utf-8",
    )
    json_out = tmp_path / "out.json"
    md_out = tmp_path / "out.md"

    code = main(["audit", str(md_path), "--json", str(json_out), "--md", str(md_out), "--no-color"])
    assert code == 0
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["verdict"] == "READY FOR REVIEWER 2"
    assert payload["readiness_score"] == 100
    assert "READY FOR REVIEWER 2" in md_out.read_text(encoding="utf-8")


def test_cli_critical_returns_two_and_warning_strict_returns_one(tmp_path: Path) -> None:
    crit_md = tmp_path / "crit.md"
    crit_md.write_text("# Draft\n\nValue is TBD.\n", encoding="utf-8")
    assert main(["audit", str(crit_md), "--no-color"]) == 2

    warn_md = tmp_path / "warn.md"
    warn_md.write_text("# 1. Top\n\n### 1.1 Skip H2\n", encoding="utf-8")
    assert main(["audit", str(warn_md), "--no-color"]) == 0
    assert main(["audit", str(warn_md), "--strict", "--no-color"]) == 1


def test_cli_missing_file_returns_three() -> None:
    assert main(["audit", "nonexistent_file_xyz.docx", "--no-color"]) == 3


def test_cli_lang_override_updates_report_metadata(tmp_path: Path) -> None:
    md_path = tmp_path / "en_doc.md"
    md_path.write_text("# 1. Summary\n\nAll clean.\n", encoding="utf-8")
    json_out = tmp_path / "lang.json"
    code = main(["audit", str(md_path), "--lang", "zh", "--json", str(json_out), "--no-color"])
    assert code == 0
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["language_hint"] == "zh"


def test_cli_creates_nested_output_directories(tmp_path: Path) -> None:
    md_path = tmp_path / "clean.md"
    md_path.write_text("# 1. Summary\n\nAll clean.\n", encoding="utf-8")
    nested_html = tmp_path / "nested" / "dir" / "report.html"
    code = main(["audit", str(md_path), "--out", str(nested_html), "--no-color"])
    assert code == 0
    assert nested_html.exists()


def test_cli_rules_subcommand_and_readiness_score_cap(capsys) -> None:
    from reviewer0.models import AuditReport, Finding, Location, Severity

    code = main(["rules", "--engine", "math", "--json"])
    assert code == 0
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["total_rules"] == 8
    assert all(r["engine"] == "math" and r["name_zh"] and r["summary_zh"] for r in payload["rules"])

    # Repeated WARNING findings from the same rule are capped at 3x6=18 penalty points
    repeated = [
        Finding(
            rule_id="STYLE-001",
            engine="hygiene",
            severity=Severity.WARNING,
            title="Draft color",
            message="Non-black text",
            location=Location(paragraph_index=i),
        )
        for i in range(20)
    ]
    report = AuditReport(
        schema_version="1.0",
        source_path="doc.docx",
        data_paths=[],
        profile_requested="auto",
        profile_resolved="academic",
        language_hint="zh",
        findings=repeated,
    )
    assert report.readiness_score == 82


def test_cli_full_chinese_localization_audit_rules_and_demo(tmp_path: Path, capsys) -> None:
    md_path = tmp_path / "zh_test.md"
    md_path.write_text("# 1. 测试\n\n此处待补充。\n", encoding="utf-8")
    json_out = tmp_path / "zh.json"
    md_out = tmp_path / "zh.md"
    html_out = tmp_path / "zh.html"

    code = main(
        ["audit", str(md_path), "--lang", "zh", "--json", str(json_out), "--md", str(md_out), "--out", str(html_out), "--no-color"]
    )
    assert code == 2
    term_out = capsys.readouterr().out
    assert "审稿人 0 号拒稿" in term_out
    assert "占位符" in term_out

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["language_hint"] == "zh"
    assert "占位符" in payload["findings"][0]["title"]

    md_text = md_out.read_text(encoding="utf-8")
    assert "审阅修复清单" in md_text
    assert "修改建议" in md_text

    html_text = html_out.read_text(encoding="utf-8")
    assert 'data-lang="zh"' in html_text
    assert 'id="findingsI18nPayload"' in html_text

    assert main(["rules", "--lang", "zh"]) == 0
    rules_out = capsys.readouterr().out
    assert "Reviewer0 规则目录" in rules_out
    assert "合计/小计行或列加总错误" in rules_out

    demo_dir = tmp_path / "zh_demo"
    assert main(["demo", "--lang", "zh", "--out-dir", str(demo_dir), "--no-color"]) == 0
    assert "审阅修复清单" in (demo_dir / "sample_reviewer0_checklist.md").read_text(encoding="utf-8")


def test_cli_global_lang_switch_persists_and_respects_env(monkeypatch, capsys) -> None:
    assert main(["lang", "zh"]) == 0
    assert "zh" in capsys.readouterr().out

    # Subsequent `r0 rules` without --lang defaults to zh
    assert main(["rules"]) == 0
    assert "Reviewer0 规则目录" in capsys.readouterr().out

    # Switch back to en
    assert main(["lang", "en"]) == 0
    assert "en" in capsys.readouterr().out
    assert main(["rules"]) == 0
    assert "Reviewer0 Rules Catalog" in capsys.readouterr().out

    # Env override takes precedence
    monkeypatch.setenv("REVIEWER0_LANG", "zh")
    assert main(["rules"]) == 0
    assert "Reviewer0 规则目录" in capsys.readouterr().out
