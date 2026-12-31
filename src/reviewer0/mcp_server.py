"""Native zero-dependency stdio JSON-RPC 2.0 MCP server for Reviewer0."""

from __future__ import annotations

import contextlib
import json
import sys
from typing import Any, TextIO

from reviewer0 import __version__
from reviewer0.config import resolve_cli_lang
from reviewer0.engines.base import run_audit
from reviewer0.engines.citations import CitationsEngine
from reviewer0.engines.reconcile import ReconcileEngine
from reviewer0.models import ProfileName
from reviewer0.parsers import parse_document
from reviewer0.parsers.data_loader import load_data_sources
from reviewer0.reporters.markdown_reporter import render_markdown
from reviewer0.rules_catalog import RULES_CATALOG

SUPPORTED_PROTOCOL_VERSION = "2024-11-05"
VALID_PROFILES = {"auto", "academic", "business", "general"}
KNOWN_TOOLS = {"audit_document", "reconcile_table_with_data", "check_citations", "list_rules"}

SERVER_INSTRUCTIONS = (
    "Reviewer0 is a local-first, deterministic, strictly read-only manuscript and report auditor "
    "(zero LLM API key, exact Decimal arithmetic, OOXML inspection). "
    "Use `audit_document` for a complete 4-engine / 27-rule audit returning JSON findings, "
    "readiness score (0-100), verdict, and an actionable Markdown fix checklist. "
    "Use `reconcile_table_with_data` when you only need Engine 2 (RECON-001..008) to cross-check "
    "prose claims and tables against a CSV/TSV/XLSX/JSON source file. "
    "Use `check_citations` when you only need Engine 3 (CITE-001..006) for Table/Figure cross-references, "
    "bidirectional bibliography pairing, duplicates, and optional zero-key online DOI/arXiv/OpenAlex verification. "
    "Use `list_rules` to inspect all 27 rule IDs, severities, and bilingual (EN/ZH) descriptions."
)

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "audit_document",
        "description": (
            "Run a deterministic Reviewer0 audit on a local .docx, .md, or .txt manuscript "
            "with optional external .csv/.tsv/.xlsx/.json data files. Returns structured JSON "
            "findings, readiness score, verdict, and an actionable Markdown fix checklist."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "doc_path": {
                    "type": "string",
                    "description": "Path to the target manuscript (.docx, .md, .markdown, .txt, .tex, .pdf).",
                },
                "data_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of source data file paths (.csv, .tsv, .xlsx, .json, .bib).",
                    "default": [],
                },
                "profile": {
                    "type": "string",
                    "enum": ["auto", "academic", "business", "general"],
                    "description": "Audit rule profile (default: auto).",
                    "default": "auto",
                },
                "verify_citations": {
                    "type": "boolean",
                    "description": "Opt-in online verification of DOIs/arXiv IDs/titles via free public APIs.",
                    "default": False,
                },
                "strict": {
                    "type": "boolean",
                    "description": "Flag whether WARNING findings should mark the report as failed.",
                    "default": False,
                },
                "lang": {
                    "type": "string",
                    "enum": ["auto", "en", "zh"],
                    "description": "Output language for diagnostics & checklist (auto, en, or zh).",
                    "default": "auto",
                },
                "disabled_rules": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of rule IDs to suppress (e.g. ['MATH-006', 'CITE-005']).",
                    "default": [],
                },
            },
            "required": ["doc_path"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Audit Manuscript & Source Data",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
    {
        "name": "reconcile_table_with_data",
        "description": (
            "Run Engine 2 (RECON-001..007) to deterministically reconcile prose claims, "
            "document tables, and an external CSV/TSV/XLSX/JSON source table (including "
            "descriptive-statistics recomputation, sign flips, 100x slips, and unit mismatches)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "doc_path": {
                    "type": "string",
                    "description": "Path to target document (.docx, .md, .txt, .tex, .pdf).",
                },
                "data_path": {
                    "type": "string",
                    "description": "Path to source data file (.csv, .tsv, .xlsx, .json).",
                },
                "profile": {
                    "type": "string",
                    "enum": ["auto", "academic", "business", "general"],
                    "description": "Audit rule profile controlling domain-specific checks such as academic three-line tables (default: auto).",
                    "default": "auto",
                },
                "lang": {
                    "type": "string",
                    "enum": ["auto", "en", "zh"],
                    "description": "Output language for reconciliation diagnostics: 'auto', 'en', or 'zh' (default: auto).",
                    "default": "auto",
                },
            },
            "required": ["doc_path", "data_path"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Reconcile Tables With Source Data",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "check_citations",
        "description": (
            "Run Engine 3 (CITE-001..006) to audit Table/Figure cross-references, numbering gaps, "
            "orphan floats, bidirectional numeric/author-year bibliography pairing, duplicates, "
            "and optional zero-key online DOI/arXiv/OpenAlex verification."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "doc_path": {
                    "type": "string",
                    "description": "Path to target document (.docx, .md, .txt, .tex, .pdf).",
                },
                "verify_online": {
                    "type": "boolean",
                    "description": "Opt-in online verification against free CrossRef/arXiv/OpenAlex APIs.",
                    "default": False,
                },
                "profile": {
                    "type": "string",
                    "enum": ["auto", "academic", "business", "general"],
                    "description": "Audit rule profile controlling bibliography checks such as missing References enforcement (default: auto).",
                    "default": "auto",
                },
                "lang": {
                    "type": "string",
                    "enum": ["auto", "en", "zh"],
                    "description": "Output language for citation diagnostics: 'auto', 'en', or 'zh' (default: auto).",
                    "default": "auto",
                },
            },
            "required": ["doc_path"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Check Cross-References & Citations",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
    {
        "name": "list_rules",
        "description": (
            "Return the complete catalog of all 27 deterministic Reviewer0 audit rules "
            "(MATH-001..008, RECON-001..008, CITE-001..006, STYLE-001..005)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "annotations": {
            "title": "List Reviewer0 Audit Rules",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
]


def _coerce_profile(value: Any) -> ProfileName:
    raw = str(value or "auto")
    if raw in VALID_PROFILES:
        return raw  # type: ignore[return-value]
    raise ValueError(f"Invalid profile '{raw}'. Choose from: auto, academic, business, general.")


def _tool_text_result(payload: dict[str, Any], *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(payload, ensure_ascii=False, indent=2),
            }
        ],
        "isError": is_error,
    }


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "list_rules":
        return _tool_text_result(
            {
                "version": __version__,
                "total_rules": len(RULES_CATALOG),
                "rules": RULES_CATALOG,
            }
        )

    if name == "audit_document":
        doc_path = arguments.get("doc_path")
        if not isinstance(doc_path, str) or not doc_path.strip():
            raise ValueError("Missing required string argument 'doc_path'.")
        data_paths_raw = arguments.get("data_paths") or []
        if not isinstance(data_paths_raw, list) or not all(isinstance(p, str) for p in data_paths_raw):
            raise ValueError("Argument 'data_paths' must be an array of file path strings.")
        profile = _coerce_profile(arguments.get("profile", "auto"))
        verify_citations = bool(arguments.get("verify_citations", False))
        strict = bool(arguments.get("strict", False))
        raw_lang = arguments.get("lang")
        lang = resolve_cli_lang(str(raw_lang) if isinstance(raw_lang, str) else None)
        disabled_raw = arguments.get("disabled_rules") or []
        disabled_rules = [str(r) for r in disabled_raw] if isinstance(disabled_raw, list) else []

        doc = parse_document(doc_path)
        sources = load_data_sources(data_paths_raw) if data_paths_raw else []
        report = run_audit(
            doc,
            sources,
            profile=profile,
            verify_citations=verify_citations,
            lang=lang,  # type: ignore[arg-type]
            disabled_rules=disabled_rules,
        )
        data = report.to_dict()
        data["passed"] = report.critical_count == 0 and (not strict or report.warning_count == 0)
        data["markdown_checklist"] = render_markdown(report)
        return _tool_text_result(data)

    if name == "reconcile_table_with_data":
        doc_path = arguments.get("doc_path")
        data_path = arguments.get("data_path")
        if not isinstance(doc_path, str) or not doc_path.strip():
            raise ValueError("Missing required string argument 'doc_path'.")
        if not isinstance(data_path, str) or not data_path.strip():
            raise ValueError("Missing required string argument 'data_path'.")
        profile = _coerce_profile(arguments.get("profile", "auto"))
        raw_lang = arguments.get("lang")
        lang = resolve_cli_lang(str(raw_lang) if isinstance(raw_lang, str) else None)

        doc = parse_document(doc_path)
        sources = load_data_sources([data_path])
        report = run_audit(
            doc,
            sources,
            profile=profile,
            engines=[ReconcileEngine()],
            lang=lang,  # type: ignore[arg-type]
        )
        return _tool_text_result(report.to_dict())

    if name == "check_citations":
        doc_path = arguments.get("doc_path")
        if not isinstance(doc_path, str) or not doc_path.strip():
            raise ValueError("Missing required string argument 'doc_path'.")
        verify_online = bool(arguments.get("verify_online", False))
        profile = _coerce_profile(arguments.get("profile", "auto"))
        raw_lang = arguments.get("lang")
        lang = resolve_cli_lang(str(raw_lang) if isinstance(raw_lang, str) else None)

        doc = parse_document(doc_path)
        report = run_audit(
            doc,
            [],
            profile=profile,
            verify_citations=verify_online,
            engines=[CitationsEngine()],
            lang=lang,  # type: ignore[arg-type]
        )
        return _tool_text_result(report.to_dict())

    raise ValueError(f"Unknown tool: '{name}'.")


def handle_jsonrpc_message(message: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP message and return a response dict (or None for notifications)."""
    msg_id = message.get("id")
    method = message.get("method")
    params = message.get("params") or {}

    if not isinstance(method, str):
        if msg_id is None:
            return None
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32600, "message": "Invalid Request: missing method string."},
        }

    # Notifications have no id and expect no reply
    if msg_id is None or method.startswith("notifications/"):
        return None

    if method == "initialize":
        client_proto = params.get("protocolVersion") if isinstance(params, dict) else None
        proto = client_proto if isinstance(client_proto, str) else SUPPORTED_PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": "reviewer0",
                    "version": __version__,
                },
                "instructions": SERVER_INSTRUCTIONS,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": TOOL_DEFINITIONS},
        }

    if method == "tools/call":
        if not isinstance(params, dict):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "Invalid params for tools/call."},
            }
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(tool_name, str) or not isinstance(arguments, dict):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "tools/call requires string 'name' and object 'arguments'."},
            }
        if tool_name not in KNOWN_TOOLS:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": f"Unknown tool: '{tool_name}'."},
            }
        try:
            result = _call_tool(tool_name, arguments)
            return {"jsonrpc": "2.0", "id": msg_id, "result": result}
        except (FileNotFoundError, ValueError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": _tool_text_result({"error": str(exc)}, is_error=True),
            }
        except Exception as exc:  # pragma: no cover - defensive runtime guard
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": _tool_text_result({"error": f"Internal error: {exc}"}, is_error=True),
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: '{method}'."},
    }


def serve_stdio(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    """Run the newline-delimited JSON-RPC 2.0 MCP loop over stdio."""
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout

    # Ensure UTF-8 streams on Windows when running as real CLI process
    if stdin is None and hasattr(in_stream, "reconfigure"):
        with contextlib.suppress(OSError, ValueError):
            in_stream.reconfigure(encoding="utf-8")
    if stdout is None and hasattr(out_stream, "reconfigure"):
        with contextlib.suppress(OSError, ValueError):
            out_stream.reconfigure(encoding="utf-8")

    for line in in_stream:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            out_stream.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
            out_stream.flush()
            continue

        if not isinstance(msg, dict):
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: expected JSON object."},
            }
            out_stream.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
            out_stream.flush()
            continue

        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            out_stream.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out_stream.flush()
    return 0
