"""Integration tests for Reviewer0 native stdio MCP server and `r0 demo`."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from reviewer0.cli import main
from reviewer0.demo import create_demo_files
from reviewer0.mcp_server import handle_jsonrpc_message


def test_mcp_initialize_list_tools_and_list_rules() -> None:
    init_resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "pytest"}},
        }
    )
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "reviewer0"
    assert init_resp["result"]["protocolVersion"] == "2024-11-05"
    assert isinstance(init_resp["result"].get("instructions"), str)
    assert len(init_resp["result"]["instructions"]) > 40

    # Notifications MUST return None (no response)
    assert handle_jsonrpc_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    # Ping
    ping_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert ping_resp == {"jsonrpc": "2.0", "id": 2, "result": {}}

    # Tools list & read-only annotations
    list_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    assert list_resp is not None
    tools = list_resp["result"]["tools"]
    names = {t["name"] for t in tools}
    assert names == {"audit_document", "reconcile_table_with_data", "check_citations", "list_rules"}
    for t in tools:
        assert t["annotations"]["readOnlyHint"] is True
        assert t["annotations"]["destructiveHint"] is False
        for prop_schema in t["inputSchema"].get("properties", {}).values():
            assert isinstance(prop_schema.get("description"), str)
            assert prop_schema["description"].strip()

    # Call list_rules
    rules_resp = handle_jsonrpc_message(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "list_rules", "arguments": {}}}
    )
    assert rules_resp is not None
    payload = json.loads(rules_resp["result"]["content"][0]["text"])
    assert rules_resp["result"]["isError"] is False
    assert payload["total_rules"] == 27
    assert all(r.get("name_zh") and r.get("summary_zh") for r in payload["rules"])


def test_mcp_tool_calls_audit_reconcile_citations_and_errors(tmp_path: Path) -> None:
    docx_path, csv_path = create_demo_files(tmp_path)

    # audit_document
    audit_resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "audit_document",
                "arguments": {
                    "doc_path": str(docx_path),
                    "data_paths": [str(csv_path)],
                    "profile": "academic",
                    "strict": True,
                },
            },
        }
    )
    assert audit_resp is not None
    assert audit_resp["result"]["isError"] is False
    audit_data = json.loads(audit_resp["result"]["content"][0]["text"])
    assert audit_data["verdict"] == "REJECTED BY REVIEWER 0"
    assert audit_data["passed"] is False
    rule_ids = {f["rule_id"] for f in audit_data["findings"]}
    assert {"MATH-001", "MATH-003", "RECON-005", "CITE-001", "CITE-003", "STYLE-001", "STYLE-002", "STYLE-003"}.issubset(rule_ids)
    assert "markdown_checklist" in audit_data

    # audit_document with disabled_rules suppresses specified rule
    disabled_resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 16,
            "method": "tools/call",
            "params": {
                "name": "audit_document",
                "arguments": {
                    "doc_path": str(docx_path),
                    "data_paths": [str(csv_path)],
                    "profile": "academic",
                    "disabled_rules": ["STYLE-003"],
                },
            },
        }
    )
    assert disabled_resp is not None
    assert disabled_resp["result"]["isError"] is False
    disabled_data = json.loads(disabled_resp["result"]["content"][0]["text"])
    assert "STYLE-003" not in {f["rule_id"] for f in disabled_data["findings"]}

    # reconcile_table_with_data
    recon_resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "reconcile_table_with_data",
                "arguments": {"doc_path": str(docx_path), "data_path": str(csv_path)},
            },
        }
    )
    assert recon_resp is not None
    recon_data = json.loads(recon_resp["result"]["content"][0]["text"])
    assert all(f["engine"] == "reconcile" for f in recon_data["findings"])
    assert any(f["rule_id"] == "RECON-005" for f in recon_data["findings"])

    # check_citations with lang="zh"
    cite_resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {"name": "check_citations", "arguments": {"doc_path": str(docx_path), "lang": "zh"}},
        }
    )
    assert cite_resp is not None
    cite_data = json.loads(cite_resp["result"]["content"][0]["text"])
    assert all(f["engine"] == "citations" for f in cite_data["findings"])
    assert any(f["rule_id"] == "CITE-001" for f in cite_data["findings"])
    assert any(any("\u4e00" <= ch <= "\u9fff" for ch in f["title"]) for f in cite_data["findings"])

    # Missing file returns isError=True cleanly instead of crashing
    err_resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/call",
            "params": {"name": "audit_document", "arguments": {"doc_path": str(tmp_path / "missing.docx")}},
        }
    )
    assert err_resp is not None
    assert err_resp["result"]["isError"] is True

    # Unknown method returns JSON-RPC -32601
    unknown_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 14, "method": "nonexistent/method"})
    assert unknown_resp is not None
    assert unknown_resp["error"]["code"] == -32601

    # Unknown tool returns JSON-RPC -32602
    unknown_tool = handle_jsonrpc_message(
        {"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": {"name": "no_such_tool", "arguments": {}}}
    )
    assert unknown_tool is not None
    assert unknown_tool["error"]["code"] == -32602


def test_mcp_stdio_subprocess_roundtrip() -> None:
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_rules", "arguments": {}}},
    ]
    stdin_payload = "\n".join(json.dumps(m) for m in messages) + "\n"
    proc = subprocess.run(
        [sys.executable, "-m", "reviewer0", "mcp"],
        input=stdin_payload,
        text=True,
        capture_output=True,
        encoding="utf-8",
        timeout=15,
        check=True,
    )
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 3  # notification produces no line
    responses = [json.loads(ln) for ln in lines]
    assert [r["id"] for r in responses] == [1, 2, 3]
    assert responses[2]["result"]["isError"] is False


def test_cli_demo_generates_sample_and_reports(tmp_path: Path) -> None:
    out_dir = tmp_path / "demo_bundle"
    code = main(["demo", "--out-dir", str(out_dir), "--no-color"])
    assert code == 0
    assert (out_dir / "sample_report.docx").exists()
    assert (out_dir / "sample_metrics.csv").exists()
    assert (out_dir / "sample_reviewer0_report.html").exists()
    assert (out_dir / "sample_reviewer0_checklist.md").exists()
    json_payload = json.loads((out_dir / "sample_reviewer0_report.json").read_text(encoding="utf-8"))
    assert json_payload["verdict"] == "REJECTED BY REVIEWER 0"
    assert json_payload["counts"]["total"] >= 8
