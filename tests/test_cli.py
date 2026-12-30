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
