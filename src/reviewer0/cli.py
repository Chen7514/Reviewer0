"""Command-line interface for Reviewer0 (`reviewer0` / `r0`)."""

from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path

from reviewer0 import __version__
from reviewer0.engines.base import run_audit
from reviewer0.parsers import parse_document
from reviewer0.parsers.data_loader import load_data_sources
from reviewer0.reporters import render_html, render_json, render_markdown, render_terminal


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="r0",
        description="Reviewer0 — Let Reviewer 0 roast your draft before Reviewer 2 does.",
    )
    parser.add_argument("--version", action="version", version=f"reviewer0 {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    audit_p = sub.add_parser("audit", help="Run deterministic audit on a .docx or .md manuscript.")
    audit_p.add_argument("doc", help="Path to target document (.docx, .md, .txt).")
    audit_p.add_argument(
        "--data",
        nargs="+",
        default=[],
        help="Optional external source data files (.csv, .tsv, .xlsx, .json).",
    )
    audit_p.add_argument(
        "--profile",
        choices=["auto", "academic", "business", "general"],
        default="auto",
        help="Audit rule profile (default: auto).",
    )
    audit_p.add_argument(
        "--lang",
        choices=["auto", "en", "zh"],
        default="auto",
        help="Output language for diagnostics & reports: auto (follows document), en, or zh.",
    )
    audit_p.add_argument(
        "--verify-citations",
        action="store_true",
        help="Opt-in online verification of DOIs/titles via free public academic APIs.",
    )
    audit_p.add_argument("--out", dest="html_out", help="Write self-contained interactive HTML report to file.")
    audit_p.add_argument("--json", dest="json_out", help="Write JSON report to file (or '-' for stdout).")
    audit_p.add_argument("--md", dest="md_out", help="Write Markdown fix checklist to file.")
    audit_p.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if WARNING findings are present (CRITICAL always exits 2).",
    )
    audit_p.add_argument("--no-color", action="store_true", help="Disable ANSI colors in terminal output.")

    ui_p = sub.add_parser("ui", help="Launch localhost-only drag-and-drop web workbench.")
    ui_p.add_argument("--port", type=int, default=8765, help="Local port to bind on 127.0.0.1 (default: 8765).")
    ui_p.add_argument("--no-open", action="store_true", help="Do not automatically open the browser.")

    sub.add_parser("mcp", help="Start native stdio JSON-RPC 2.0 MCP server (read-only tools).")

    demo_p = sub.add_parser("demo", help="Generate sample .docx + .csv with planted defects and run audit.")
    demo_p.add_argument(
        "--out-dir",
        default="./reviewer0_demo",
        help="Output directory for generated demo files and reports (default: ./reviewer0_demo).",
    )
    demo_p.add_argument(
        "--lang",
        choices=["auto", "en", "zh"],
        default="auto",
        help="Output language for demo reports (auto, en, or zh).",
    )
    demo_p.add_argument("--no-color", action="store_true", help="Disable ANSI colors in terminal output.")

    rules_p = sub.add_parser("rules", help="List all 25 deterministic Reviewer0 audit rules.")
    rules_p.add_argument(
        "--engine",
        choices=["math", "reconcile", "citations", "hygiene"],
        help="Filter rules by engine.",
    )
    rules_p.add_argument(
        "--lang",
        choices=["en", "zh"],
        default="en",
        help="Language for rule names & summaries (en or zh).",
    )
    rules_p.add_argument("--json", dest="as_json", action="store_true", help="Output rules catalog as JSON.")

    return parser


def _cmd_audit(args: argparse.Namespace) -> int:
    try:
        doc = parse_document(args.doc)
        data_sources = load_data_sources(args.data) if args.data else []
        report = run_audit(
            doc,
            data_sources,
            profile=args.profile,
            verify_citations=args.verify_citations,
            lang=args.lang,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return 3

    try:
        if args.json_out == "-":
            print(render_json(report))
        else:
            use_color = sys.stdout.isatty() and not args.no_color
            print(render_terminal(report, color=use_color))
            if args.json_out:
                json_path = Path(args.json_out)
                json_path.parent.mkdir(parents=True, exist_ok=True)
                json_path.write_text(render_json(report), encoding="utf-8")

        if args.html_out:
            out_path = Path(args.html_out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(render_html(report), encoding="utf-8")
            if args.json_out != "-":
                print(f"\nHTML report written to: {out_path.resolve()}")

        if args.md_out:
            md_path = Path(args.md_out)
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_path.write_text(render_markdown(report), encoding="utf-8")
    except OSError as exc:
        print(f"Error writing output: {exc}", file=sys.stderr)
        return 3

    if report.critical_count > 0:
        return 2
    if args.strict and report.warning_count > 0:
        return 1
    return 0


def _cmd_ui(args: argparse.Namespace) -> int:
    from reviewer0.ui.server import run_ui_server

    return run_ui_server(port=args.port, open_browser=not args.no_open)


def _cmd_mcp() -> int:
    from reviewer0.mcp_server import serve_stdio

    return serve_stdio()


def _cmd_demo(args: argparse.Namespace) -> int:
    from reviewer0.demo import run_demo

    try:
        docx_path, csv_path, report = run_demo(args.out_dir, generate_reports=True, lang=args.lang)
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return 3

    use_color = sys.stdout.isatty() and not args.no_color
    print(render_terminal(report, color=use_color))
    out_dir = Path(args.out_dir).resolve()
    print(f"\nDemo inputs : {docx_path.resolve()} | {csv_path.resolve()}")
    print(f"Demo reports: {out_dir / 'sample_reviewer0_report.html'}")
    print(f"              {out_dir / 'sample_reviewer0_checklist.md'}")
    print(f"              {out_dir / 'sample_reviewer0_report.json'}")
    return 0


def _cmd_rules(args: argparse.Namespace) -> int:
    import json

    from reviewer0.rules_catalog import RULES_CATALOG

    items = [r for r in RULES_CATALOG if not args.engine or r["engine"] == args.engine]
    if args.as_json:
        print(json.dumps({"total_rules": len(items), "rules": items}, ensure_ascii=False, indent=2))
        return 0

    if args.lang == "zh":
        print(f"Reviewer0 规则目录（共 {len(items)} 条）")
        print("-" * 78)
        for r in items:
            mode = "" if r["offline"] else " [可选联网]"
            print(f"{r['rule_id']:<10} {r['default_severity']:<8} {r['engine']:<10} {r['name_zh']}{mode}")
        return 0

    print(f"Reviewer0 Rules Catalog ({len(items)} rules)")
    print("-" * 78)
    for r in items:
        mode = "" if r["offline"] else " [opt-in online]"
        print(f"{r['rule_id']:<10} {r['default_severity']:<8} {r['engine']:<10} {r['name']}{mode}")
    return 0


def _configure_utf8_streams() -> None:
    """Reconfigure console streams to UTF-8 on Windows to avoid cp936/gbk garbling or errors."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            with contextlib.suppress(OSError, ValueError):
                stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_streams()
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "audit":
        return _cmd_audit(args)
    if args.command == "ui":
        return _cmd_ui(args)
    if args.command == "mcp":
        return _cmd_mcp()
    if args.command == "demo":
        return _cmd_demo(args)
    if args.command == "rules":
        return _cmd_rules(args)
    parser.print_help()
    return 3
