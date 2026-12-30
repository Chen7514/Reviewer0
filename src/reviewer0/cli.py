"""Command-line interface for Reviewer0 (`reviewer0` / `r0`)."""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
from pathlib import Path

from reviewer0 import __version__
from reviewer0.config import get_config_path, load_global_lang, resolve_cli_lang, save_global_lang
from reviewer0.engines.base import run_audit
from reviewer0.parsers import parse_document
from reviewer0.parsers.data_loader import load_data_sources
from reviewer0.reporters import render_html, render_json, render_markdown, render_terminal


def _build_parser() -> argparse.ArgumentParser:
    is_zh = load_global_lang() == "zh"
    parser = argparse.ArgumentParser(
        prog="r0",
        description=(
            "Reviewer0 — 在「审稿人 2 号」挑刺之前，让本地「审稿人 0 号」先把稿子拷打一遍。"
            if is_zh
            else "Reviewer0 — Let Reviewer 0 roast your draft before Reviewer 2 does."
        ),
    )
    parser.add_argument("--version", action="version", version=f"reviewer0 {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    audit_p = sub.add_parser(
        "audit",
        help="对 .docx / .md 文稿执行确定性体检。" if is_zh else "Run deterministic audit on a .docx or .md manuscript.",
    )
    audit_p.add_argument("doc", help="目标文稿路径（.docx/.md/.txt）。" if is_zh else "Path to target document (.docx, .md, .txt).")
    audit_p.add_argument(
        "--data",
        nargs="+",
        default=[],
        help="可选外部源数据文件（.csv/.tsv/.xlsx/.json）。" if is_zh else "Optional external source data files (.csv, .tsv, .xlsx, .json).",
    )
    audit_p.add_argument(
        "--profile",
        choices=["auto", "academic", "business", "general"],
        default="auto",
        help="审阅模式（默认：auto）。" if is_zh else "Audit rule profile (default: auto).",
    )
    audit_p.add_argument(
        "--lang",
        choices=["auto", "en", "zh"],
        default=None,
        help="单次覆盖输出语言（默认跟随 r0 lang 全局设置）。" if is_zh else "Override output language for this run (defaults to global `r0 lang` setting).",
    )
    audit_p.add_argument(
        "--verify-citations",
        action="store_true",
        help="可选零 Key 在线核验 DOI/标题。" if is_zh else "Opt-in online verification of DOIs/titles via free public academic APIs.",
    )
    audit_p.add_argument("--out", dest="html_out", help="导出单文件离线交互式 HTML 报告。" if is_zh else "Write self-contained interactive HTML report to file.")
    audit_p.add_argument("--json", dest="json_out", help="导出 JSON 报告（'-' 表示标准输出）。" if is_zh else "Write JSON report to file (or '-' for stdout).")
    audit_p.add_argument("--md", dest="md_out", help="导出 Markdown 修复清单。" if is_zh else "Write Markdown fix checklist to file.")
    audit_p.add_argument(
        "--strict",
        action="store_true",
        help="存在 WARNING 时返回退出码 1（CRITICAL 始终返回 2）。" if is_zh else "Exit with code 1 if WARNING findings are present (CRITICAL always exits 2).",
    )
    audit_p.add_argument("--no-color", action="store_true", help="禁用终端 ANSI 彩色输出。" if is_zh else "Disable ANSI colors in terminal output.")

    ui_p = sub.add_parser(
        "ui",
        help="启动仅监听 127.0.0.1 的本地拖拽工作台。" if is_zh else "Launch localhost-only drag-and-drop web workbench.",
    )
    ui_p.add_argument("--port", type=int, default=8765, help="监听端口（默认：8765）。" if is_zh else "Local port to bind on 127.0.0.1 (default: 8765).")
    ui_p.add_argument("--no-open", action="store_true", help="启动时不自动打开浏览器。" if is_zh else "Do not automatically open the browser.")

    sub.add_parser(
        "mcp",
        help="启动零依赖 stdio JSON-RPC 2.0 MCP 服务（只读工具）。" if is_zh else "Start native stdio JSON-RPC 2.0 MCP server (read-only tools).",
    )

    demo_p = sub.add_parser(
        "demo",
        help="生成含真实缺陷的示例 .docx + .csv 并运行体检。" if is_zh else "Generate sample .docx + .csv with planted defects and run audit.",
    )
    demo_p.add_argument(
        "--out-dir",
        default="./reviewer0_demo",
        help="示例文件与报告输出目录（默认：./reviewer0_demo）。" if is_zh else "Output directory for generated demo files and reports (default: ./reviewer0_demo).",
    )
    demo_p.add_argument(
        "--lang",
        choices=["auto", "en", "zh"],
        default=None,
        help="单次覆盖示例报告语言（默认跟随 r0 lang 全局设置）。" if is_zh else "Override demo report language (defaults to global `r0 lang` setting).",
    )
    demo_p.add_argument("--no-color", action="store_true", help="禁用终端 ANSI 彩色输出。" if is_zh else "Disable ANSI colors in terminal output.")

    rules_p = sub.add_parser(
        "rules",
        help="查看全部 25 条确定性审阅规则。" if is_zh else "List all 25 deterministic Reviewer0 audit rules.",
    )
    rules_p.add_argument(
        "--engine",
        choices=["math", "reconcile", "citations", "hygiene"],
        help="按引擎筛选规则。" if is_zh else "Filter rules by engine.",
    )
    rules_p.add_argument(
        "--lang",
        choices=["en", "zh"],
        default=None,
        help="规则名称与说明语言（默认跟随 r0 lang）。" if is_zh else "Language for rule names & summaries (defaults to global `r0 lang`).",
    )
    rules_p.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出规则目录。" if is_zh else "Output rules catalog as JSON.")

    lang_p = sub.add_parser(
        "lang",
        help="查看或全局切换默认语言（auto / en / zh）。" if is_zh else "View or switch the global default language (auto / en / zh).",
    )
    lang_p.add_argument(
        "value",
        nargs="?",
        choices=["auto", "en", "zh"],
        help="要持久化的默认语言：auto / en / zh。" if is_zh else "Language to persist globally: auto, en, or zh.",
    )

    return parser


def _cmd_audit(args: argparse.Namespace) -> int:
    effective_lang = resolve_cli_lang(args.lang)
    try:
        doc = parse_document(args.doc)
        data_sources = load_data_sources(args.data) if args.data else []
        report = run_audit(
            doc,
            data_sources,
            profile=args.profile,
            verify_citations=args.verify_citations,
            lang=effective_lang,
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
                if report.language_hint == "zh":
                    print(f"\nHTML 报告已生成: {out_path.resolve()}")
                else:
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

    effective_lang = resolve_cli_lang(args.lang)
    try:
        docx_path, csv_path, report = run_demo(args.out_dir, generate_reports=True, lang=effective_lang)
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return 3

    use_color = sys.stdout.isatty() and not args.no_color
    print(render_terminal(report, color=use_color))
    out_dir = Path(args.out_dir).resolve()
    if report.language_hint == "zh":
        print(f"\n示例输入: {docx_path.resolve()} | {csv_path.resolve()}")
        print(f"示例报告: {out_dir / 'sample_reviewer0_report.html'}")
        print(f"          {out_dir / 'sample_reviewer0_checklist.md'}")
        print(f"          {out_dir / 'sample_reviewer0_report.json'}")
    else:
        print(f"\nDemo inputs : {docx_path.resolve()} | {csv_path.resolve()}")
        print(f"Demo reports: {out_dir / 'sample_reviewer0_report.html'}")
        print(f"              {out_dir / 'sample_reviewer0_checklist.md'}")
        print(f"              {out_dir / 'sample_reviewer0_report.json'}")
    return 0


def _cmd_rules(args: argparse.Namespace) -> int:
    import json

    from reviewer0.rules_catalog import RULES_CATALOG

    effective_lang = args.lang if args.lang in {"en", "zh"} else ("zh" if load_global_lang() == "zh" else "en")
    items = [r for r in RULES_CATALOG if not args.engine or r["engine"] == args.engine]
    if args.as_json:
        print(json.dumps({"total_rules": len(items), "rules": items}, ensure_ascii=False, indent=2))
        return 0

    if effective_lang == "zh":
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


def _cmd_lang(args: argparse.Namespace) -> int:
    cfg_path = get_config_path()
    if args.value is not None:
        save_global_lang(args.value)
        if args.value == "zh":
            print(f"已将 Reviewer0 全局默认语言切换为：zh（简体中文）\n配置文件：{cfg_path}")
        elif args.value == "en":
            print(f"Global default language set to: en (English)\nConfig file: {cfg_path}")
        else:
            print(f"Global default language set to: auto (follow document/browser)\nConfig file: {cfg_path}")
        return 0

    current = load_global_lang()
    env_override = os.environ.get("REVIEWER0_LANG", "").strip()
    if current == "zh":
        print(f"当前全局默认语言：{current}")
        if env_override:
            print(f"环境变量覆盖：REVIEWER0_LANG={env_override}")
        print(f"配置文件：{cfg_path}")
    else:
        print(f"Current global default language: {current}")
        if env_override:
            print(f"Environment override: REVIEWER0_LANG={env_override}")
        print(f"Config file: {cfg_path}")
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
    if args.command == "lang":
        return _cmd_lang(args)
    parser.print_help()
    return 3
