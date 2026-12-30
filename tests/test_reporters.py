"""Unit and integration tests for HTML reporter, CLI --out, and localhost UI server."""

from __future__ import annotations

import base64
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

from docx import Document

from reviewer0.cli import main
from reviewer0.engines.base import run_audit
from reviewer0.parsers.markdown_parser import parse_markdown_text
from reviewer0.reporters.html_reporter import render_html
from reviewer0.ui.server import LOCAL_HOST, create_server


def test_html_reporter_renders_findings_and_escapes_xss() -> None:
    md = """# 1. Results

As shown in Table 1, Revenue growth was 15.3% <script>alert(1)</script> and TBD.

Table 1. Performance
| Metric | Growth | p-value |
| --- | --- | --- |
| Revenue | 13.5% | 0.082** |

Note: * p < 0.10, ** p < 0.05, *** p < 0.01.
"""
    report = run_audit(parse_markdown_text(md))
    html_out = render_html(report)

    assert "<!DOCTYPE html>" in html_out
    assert "REJECTED BY REVIEWER 0" in html_out
    assert "RECON-001" in html_out
    assert "MATH-003" in html_out  # nested Decimal thresholds dict must serialize cleanly
    assert "STYLE-003" in html_out
    assert "Observed in Draft" in html_out
    assert "Expected / Source" in html_out
    # Zero external CDN links
    assert "https://cdn" not in html_out and "http://cdn" not in html_out
    # XSS payload must be escaped inside body and script payload
    assert "<script>alert(1)</script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out


def test_html_reporter_clean_empty_state() -> None:
    md = """# 1. Summary

See Table 1 below.

Table 1. Clean Totals
| Item | Value |
| --- | --- |
| A | 10 |
| B | 20 |
| Total | 30 |
"""
    report = run_audit(parse_markdown_text(md))
    html_out = render_html(report)
    assert "READY FOR REVIEWER 2" in html_out
    assert "Zero deterministic issues detected" in html_out


def test_cli_out_writes_html_report(tmp_path: Path) -> None:
    md_path = tmp_path / "draft.md"
    md_path.write_text("# 1. Draft\n\nPlaceholder TBD.\n", encoding="utf-8")
    html_path = tmp_path / "report.html"

    code = main(["audit", str(md_path), "--out", str(html_path), "--no-color"])
    assert code == 2
    assert html_path.exists()
    content = html_path.read_text(encoding="utf-8")
    assert "STYLE-003" in content
    assert "REJECTED BY REVIEWER 0" in content


def test_local_ui_server_health_index_and_docx_csv_audit(tmp_path: Path) -> None:
    server = create_server(port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://{LOCAL_HOST}:{port}"

    try:
        # 1) GET /health
        with urllib.request.urlopen(f"{base_url}/health", timeout=5) as resp:
            assert resp.status == 200
            health = json.loads(resp.read().decode("utf-8"))
            assert health["ok"] is True

        # 2) GET /
        with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
            assert resp.status == 200
            index_html = resp.read().decode("utf-8")
            assert "Reviewer0" in index_html
            assert "Drop Manuscript" in index_html

        # 3) POST /api/audit with real .docx + .csv
        docx_path = tmp_path / "paper.docx"
        doc = Document()
        doc.add_heading("1. Results", level=1)
        doc.add_paragraph("As shown in Table 1, RF RMSE is 0.120.")
        doc.add_paragraph("Table 1. Model Errors")
        tbl = doc.add_table(rows=3, cols=2)
        tbl.rows[0].cells[0].text = "Model"
        tbl.rows[0].cells[1].text = "RMSE"
        tbl.rows[1].cells[0].text = "OLS"
        tbl.rows[1].cells[1].text = "0.145"
        tbl.rows[2].cells[0].text = "RF"
        tbl.rows[2].cells[1].text = "0.199"
        doc.save(str(docx_path))

        csv_bytes = b"Model,RMSE\nOLS,0.145\nRF,0.120\n"
        payload = json.dumps(
            {
                "document": {
                    "name": "paper.docx",
                    "content_b64": base64.b64encode(docx_path.read_bytes()).decode("ascii"),
                },
                "data_files": [
                    {
                        "name": "metrics.csv",
                        "content_b64": base64.b64encode(csv_bytes).decode("ascii"),
                    }
                ],
                "profile": "academic",
                "verify_citations": False,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            f"{base_url}/api/audit",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            assert resp.status == 200
            res = json.loads(resp.read().decode("utf-8"))
            assert res["ok"] is True
            assert res["report"]["verdict"] == "REJECTED BY REVIEWER 0"
            rule_ids = {f["rule_id"] for f in res["report"]["findings"]}
            assert "RECON-001" in rule_ids
            assert "RECON-005" in rule_ids
            assert "<!DOCTYPE html>" in res["html"]
            assert "# Reviewer0 Audit Checklist" in res["markdown"]

        # 4) Reject unsupported extension cleanly
        bad_payload = json.dumps(
            {
                "document": {
                    "name": "malware.exe",
                    "content_b64": base64.b64encode(b"MZ").decode("ascii"),
                }
            }
        ).encode("utf-8")
        bad_req = urllib.request.Request(
            f"{base_url}/api/audit",
            data=bad_payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(bad_req, timeout=5)
            raise AssertionError("Expected HTTP 400 for unsupported file extension")
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
