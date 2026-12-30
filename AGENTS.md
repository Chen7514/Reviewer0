# AGENTS.md — Reviewer0 Engineering Guide

Read `PROJECT_BLUEPRINT.md` first. It is the canonical source of truth for architecture, rule IDs, CLI/MCP contracts, and phase gates.

## Core Design Invariants
1. **Zero LLM / API-Key Dependency**: All 4 core engines MUST run deterministically offline using Python standard library (`decimal.Decimal`, `re`, `sqlite3`, `csv`, `json`, `urllib.request`) plus ultra-lightweight dependencies (`python-docx`, `openpyxl`). Never add heavy ML dependencies (`pandas`, `numpy`, `torch`, `scipy`).
2. **Low False-Positive Discipline**: Never ship a rule without both positive (faulty) AND negative (clean edge-case) unit tests. Rounding tolerance, cumulative columns, train/test split sample sizes, and custom significance legends must be handled explicitly.
3. **Bilingual First-Class Support**: Every parser, number extractor, caption detector, and citation matcher must work cleanly on both English (`Table 2`, `Fig. 1`, `Total`, `p < 0.05`, `(Smith et al., 2024)`) and Chinese (`表 2`, `图 1`, `合计`, `占比`, `同比增长`, `张三等 (2023)`).
4. **Privacy & Safety**: Local UI binds strictly to `127.0.0.1`. Online citation lookup (`--verify-citations`) is strictly opt-in, cached locally, and degrades gracefully offline. MCP tools are strictly read-only.
5. **Cross-Platform UTF-8**: Always pass `encoding="utf-8"` for file I/O and verify Windows PowerShell compatibility (no Unix-only shell assumptions).

## Standard Verification Commands
- Lint: `ruff check src tests benchmarks`
- Tests: `pytest -q`
- Benchmark (Phase 3+): `python -m benchmarks.evaluate`
- Smoke CLI: `python -m reviewer0 audit examples/sample_report.docx --data examples/sample_metrics.csv --out _tmp_report.html`

## Current Roadmap Status
- [x] Phase 0: Folder created (`D:\Reviewer0`), `PROJECT_BLUEPRINT.md` (25 rules, profile-aware, FP-hardened) & `AGENTS.md` finalized.
- [x] Phase 1: Package scaffold + Parsers + Engine 1 (`MATH-001..007`) + Engine 4 (`STYLE-001..005`) + CLI + 27/27 tests passing.
- [x] Phase 2: Engine 2 (`RECON-001..007`) + Engine 3 (`CITE-001..006`) + 45/45 tests passing.
- [x] Phase 3: Interactive HTML report + Local Web UI + 60-doc planted-fault benchmark (Precision 100%, Recall 100%, Clean FPR 0%, 50/50 tests passing).
- [x] Phase 4: Native stdio MCP server (`r0 mcp`, 4 read-only tools, 25-rule catalog) + `r0 demo` + `examples/` + GitHub Actions CI matrix + 54/54 tests passing.
- [x] Phase 5: Bilingual `README.md` / `README.zh-CN.md` + `assets/` real screenshots + `pyproject.toml` readme update (ready for GitHub/PyPI/Glama push & launch).
