# Reviewer0

**Let Reviewer 0 roast your draft before Reviewer 2 does.**

> **简体中文默认主页：[README.md](https://github.com/Chen7514/Reviewer0/blob/master/README.md)** — Full Simplified Chinese UI, terminal output, Markdown checklists, HTML report toggle, and `r0 lang zh` global switching supported.

*Zero-API-key, local-first, deterministic auditor for academic manuscripts and financial/business reports.*

[![PyPI](https://img.shields.io/pypi/v/reviewer0)](https://pypi.org/project/reviewer0/)
[![CI](https://github.com/Chen7514/Reviewer0/actions/workflows/ci.yml/badge.svg)](https://github.com/Chen7514/Reviewer0/actions/workflows/ci.yml)
[![Glama MCP](https://glama.ai/mcp/servers/Chen7514/Reviewer0/badges/score.svg)](https://glama.ai/mcp/servers/Chen7514/Reviewer0)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Zero API Key](https://img.shields.io/badge/LLM_API_Key-None-brightgreen)
![MCP Ready](https://img.shields.io/badge/MCP-stdio_read--only-informational)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-chen7514-reviewer0-575cfc64/badge.svg)](https://www.tensorblock.co/mcp/servers/github-chen7514-reviewer0-575cfc64)


[简体中文](https://github.com/Chen7514/Reviewer0/blob/master/README.md) · [English](https://github.com/Chen7514/Reviewer0/blob/master/README_EN.md) · [Blueprint](https://github.com/Chen7514/Reviewer0/blob/master/PROJECT_BLUEPRINT.md) · [Examples](https://github.com/Chen7514/Reviewer0/blob/master/examples/README.md) · [Changelog](https://github.com/Chen7514/Reviewer0/blob/master/CHANGELOG.md)

---

Reviewer0 (`reviewer0`, CLI alias `r0`) checks your `.docx`, `.md`, `.txt`, `.tex`, or `.pdf` (via optional `pip install "reviewer0[pdf]"`) draft—alongside optional `.csv` / `.tsv` / `.xlsx` / `.json` / `.bib` source files—and exposes the mistakes that survive spellcheck and human fatigue: **table totals that don't add up, prose numbers that contradict tables or raw CSVs, flipped signs, 100× percent slips, unit-conversion blunders (`bps` vs `%`, `万元` vs `亿元`), dangling citations, leftover red/blue draft text, unaccepted Word tracked changes, and non-three-line academic tables.**

No LLM API key. No tokens. No cloud upload. Every finding is backed by exact `Decimal` arithmetic, OOXML inspection, and verifiable evidence.

<p align="center">
  <img src="https://raw.githubusercontent.com/Chen7514/Reviewer0/master/assets/demo.gif" alt="Reviewer0 8-second demo: local workbench, audit report, 3-way reconcile diff, dark mode, and bilingual EN/ZH UI" width="92%" />
</p>

<details>
<summary><b>Preview static screenshots (light mode, dark mode &amp; local drag-and-drop workbench)</b></summary>
<br />
<p align="center">
  <img src="https://raw.githubusercontent.com/Chen7514/Reviewer0/master/assets/report_preview.png" alt="Reviewer0 self-contained HTML audit report (light mode)" width="90%" />
</p>
<p align="center">
  <img src="https://raw.githubusercontent.com/Chen7514/Reviewer0/master/assets/report_preview_dark.png" alt="Reviewer0 self-contained HTML audit report (dark mode)" width="90%" />
</p>
<p align="center">
  <img src="https://raw.githubusercontent.com/Chen7514/Reviewer0/master/assets/workbench_ui.png" alt="Reviewer0 localhost-only drag-and-drop web workbench" width="90%" />
</p>
</details>

---

## Why Reviewer0? (vs. Existing Tools)

Existing tools cover fragmented slices of the problem—and either force manual cell coordinates or send unpublished drafts to paid LLM APIs:

| Capability | Citation checkers (e.g. DOI-only tools) | Manual numeric scripts (CSV mapping) | LLM prompt skills | **Reviewer0** |
|---|:---:|:---:|:---:|:---:|
| Reads `.docx` (incl. OOXML colors, shading, track changes) & `.md` | Partial (mostly PDF) | No | Usually text-only | **Yes** |
| Auto-checks table arithmetic, shares, `p` vs stars, `coef / SE` | No | Manual coordinates | Hallucination-prone | **Yes (deterministic)** |
| **3-way reconciliation**: Prose ↔ Table ↔ CSV/XLSX/JSON | No | Manual mapping | Unreliable arithmetic | **Yes (automatic)** |
| Catches sign flips, 100× `%` slips, `bps`/`%`, `万元`/`亿元` | No | No | Inconsistent | **Yes** |
| Cross-refs, bibliography pairing & duplicate detection | Partial | No | Yes | **Yes** |
| Opt-in zero-key CrossRef / arXiv / OpenAlex lookup + SQLite cache | Yes | No | Needs key | **Yes** |
| **Zero API key & 100% offline-capable (private drafts stay local)** | Usually needs LLM | Yes | No | **Yes** |
| Native CLI + Drag-and-drop UI + Read-only MCP Server | Rarely | No | Prompt only | **Yes** |
| First-class English + Chinese (`表/图/合计/占比/张三等`) support | Weak | Weak | Partial | **Yes** |

### Why Not Just Ask an LLM to Review My Draft?

1. **AI coding didn't replace `pytest` or `ruff`—it made them more essential.** The more people draft papers and reports with LLMs, the more subtle numeric mismatches, flipped signs, and hallucinated citations sneak in. Reviewer0 is the deterministic linter / quality gate for manuscripts.
2. **Exhaustive checks vs. probabilistic attention.** Reviewer0 runs in **< 1 second**, uses **0 tokens**, scans every cell, citation, and rule deterministically, and returns the exact same evidence 100 times out of 100.
3. **Sees what chat uploads miss—and keeps drafts private.** Native OOXML inspection catches unaccepted `<w:ins>`/`<w:del>` tracked changes, leftover red/blue draft text, highlights, and three-line table borders—while keeping unpublished papers and confidential reports **100% offline on disk**.
4. **Built to pair *with* AI, not compete with it.** Let LLMs handle novelty, argumentation, and prose polish; let Reviewer0 (or let your AI agent call `r0 mcp` directly) catch every hard arithmetic, reconciliation, citation, and formatting defect before submission.

---

## 3-Line Quickstart

Install from PyPI in one line (runtime installs only two lightweight pure-Python packages: `python-docx` and `openpyxl`—no `pandas`, `numpy`, or `torch`):

```bash
pip install reviewer0
r0 demo --out-dir ./reviewer0_demo
r0 audit your_paper.docx --data results.csv --out report.html
```

Or try it with zero install using `uvx`: `uvx --from reviewer0 r0 demo` (switch global default language to Simplified Chinese anytime with `r0 lang zh`).

Or launch the **localhost-only drag-and-drop workbench** (includes a **Try Built-in Demo** button and live **EN / 中文** toggle; binds strictly to loopback):

```bash
r0 ui
```

Generated HTML reports also work completely offline with **EN / 中文 live toggle**, **clickable severity stat cards**, **Print / PDF export**, and one-click Markdown checklist copy.

### Real Catches From `r0 demo` (`examples/sample_report.docx` + `sample_metrics.csv`)

Running `r0 audit examples/sample_report.docx --data examples/sample_metrics.csv --out report.html` immediately returns **`REJECTED BY REVIEWER 0` (Score 0/100)** with **14 exact findings across 12 rules** (9 `CRITICAL`, 4 `WARNING`, 1 `INFO`):

| Severity | Rule | Real Defect Caught |
|---|---|---|
| `CRITICAL` | `MATH-001` | Table 2 `Total` row for `Revenue` reports `230`, but constituent rows sum to `215` (diff `+15`). |
| `CRITICAL` | `MATH-003` | Cell `0.082**` has 2 stars, contradicting table legend (`* p<0.10, ** p<0.05, *** p<0.01`). |
| `CRITICAL` | `RECON-001` | Prose reports RF RMSE `0.121`, while Table 1 reports `0.159`. |
| `CRITICAL` | `RECON-003` | Prose writes RF Accuracy `0.852%` — a 100× scale slip vs. Table 1 (`85.2%`). |
| `CRITICAL` | `RECON-005` | Table 1 `(RF, RMSE)` reports `0.159`, conflicting with `sample_metrics.csv` (`0.121`). |
| `CRITICAL` | `RECON-007` | Prose writes `2.5%` for `North` spread, while Table 2 declares unit `bps` (`2.5`, 100× factor). |
| `CRITICAL` | `CITE-001` | Prose in P5 references `Table 4`, which does not exist in the document. |
| `CRITICAL` | `CITE-003` | In-text citation `[3]` missing from References (only 2 entries). |
| `CRITICAL` | `STYLE-003` | Leftover draft placeholder `TBD` detected in P6. |
| `WARNING` | `CITE-003` | Reference `#2` (`Lee, K., 2022`) listed in bibliography but never cited in text. |
| `WARNING` | `STYLE-001` | Leftover yellow highlight and red draft text (`#C00000`) in P6 (2 findings). |
| `WARNING` | `STYLE-002` | Academic profile flags vertical border and blue cell shading (`#D9E2F3`) in Table 1. |
| `INFO` | `CITE-005` | Bibliography composition: 2 EN (100%), 0 ZH (0%), 2/2 recent 5 years. |

---

## 27 Deterministic Rules Across 4 Engines

Run `r0 audit` with `--profile auto|academic|business|general`. Academic-specific checks like `STYLE-002` (three-line tables) activate only under `academic` (or when `auto` detects academic cues such as Abstract/References/significance legends), so corporate reports don't get noisy false alarms.

### Engine 1 · Table Arithmetic & Statistical Self-Consistency (`MATH-001`–`MATH-008`)
- `MATH-001`: Multi-panel `Total` / `Subtotal` / `合计` / `小计` row & column arithmetic (with `Decimal` rounding drift tolerance).
- `MATH-002`: Share/weight column sum ≠ `100%` (or `1.0`); exempts cumulative, growth, and multi-select survey tables.
- `MATH-003`: `p`-value vs. significance stars mismatch (parses custom table-note legends).
- `MATH-004`: Derived `YoY` / `QoQ` / `pp` (`百分点`) change mismatch against Base and Current columns.
- `MATH-005`: Impossible statistical bounds (`Min > Median/Mean/Max`, negative `SD`/`RMSE`/`MAE`, `|r| > 1`, `R² > 1`, `Adj R² > R²`, `p ∉ [0, 1]`).
- `MATH-006`: Inconsistent decimal precision within metric columns (ignores integer count/ID columns).
- `MATH-007`: Regression `|coef / SE|` vs. reported `t`-stat and significance stars (exempts notes declaring `t`-stats or `p`-values in parentheses).
- `MATH-008`: Impossible or inverted confidence interval bounds (e.g. `[0.8, 0.2]` or out-of-range probability/correlation intervals).

### Engine 2 · Prose ↔ Table ↔ Source Data Three-Way Reconciliation (`RECON-001`–`RECON-008`)
- `RECON-001`: Prose value conflicts with referenced table (`Table X` / `表 X` / `如上表`), masking years, dates, citations, and digits inside entity labels like `沪深300`.
- `RECON-002`: Sign flip or directional verb reversal (`rose`/`fell`, `上升`/`下降`) contradicting table signs (exempts negated clauses like `did not increase` / `未下降`).
- `RECON-003`: 100× percent scale slip (`0.852%` vs `85.2%`), while allowing valid `0.852 ↔ 85.2%` decimal-to-percent display.
- `RECON-004`: Sample size (`N`) contradictions scoped by bucket (`total` vs `train`/`test`/`val`/`sub`, `obs` vs `entity`) and checked against raw dataset row counts.
- `RECON-005`: Document table vs. `.csv`/`.tsv`/`.xlsx`/`.json` cell-by-cell alignment AND automatic descriptive-statistics recomputation (`Mean`, `SD`, `Min`, `Median`, `Max`, `N`).
- `RECON-006`: Off-by-one rounding slip (`12.36% → 12.3%` warns, while valid `12.34% → 12.3%` passes).
- `RECON-007`: Unit/magnitude scale slips (`bps` vs `%`, `万元` vs `亿元`, `M` vs `B`), while passing valid conversions (`12500万元 → 1.25亿元`).
- `RECON-008`: Abstract vs. body single-valued headline metric drift.

### Engine 3 · Cross-References & Citation Integrity (`CITE-001`–`CITE-006`)
- `CITE-001`: Dangling `Table`/`Figure`/`表`/`图` references (supports Appendix IDs like `Table A1` / `表 A1`).
- `CITE-002`: Numbering gaps, duplicate caption IDs, and orphan floats never cited in prose.
- `CITE-003`: Bidirectional pairing for numeric (`[1]`, `[2-5]`) and EN/ZH author-year citations (`Smith (2024)`, `张三等（2023）`), stripping Chinese leading prepositions (`基于`/`参考`) and masking code/math/array indexing (`arr[1]`).
- `CITE-004`: **Opt-in** zero-key online lookup (`--verify-citations`) via CrossRef, arXiv, and OpenAlex with local SQLite caching and graceful offline fallback.
- `CITE-005`: Missing publication year / truncated entries + EN/ZH & recent-5-year composition summary.
- `CITE-006`: Duplicate bibliography entries by DOI or normalized `(title, year)`.

### Engine 4 · Pre-Submission Formatting & Document Hygiene (`STYLE-001`–`STYLE-005`)
- `STYLE-001`: OOXML inspection for leftover red/blue draft text (exempts headings, hyperlinks, and uniform theme colors), highlights, shading, unaccepted `<w:ins>`/`<w:del>` tracked changes, and unresolved comments.
- `STYLE-002`: Academic three-line table checks (vertical borders and colored cell shading; `academic` profile only).
- `STYLE-003`: Residual placeholders (`TBD`, `TODO`, `FIXME`, `待补充`, `[此处插图]`) and broken Word cross-reference fields (`Error! Reference source not found.`).
- `STYLE-004`: Skipped heading levels (`H1 → H3`) and duplicate numbered section prefixes (`2.1` twice).
- `STYLE-005`: Unclosed brackets and stray ASCII punctuation inside Chinese sentences (exempts lists, URLs, decimals, and code).

---

## Reproducible Benchmark (60 Bilingual Manuscripts)

Reviewer0 ships with a deterministic synthetic benchmark (`python -m benchmarks.evaluate`, seed `42`) covering **45 planted-fault manuscripts** across all **24 offline rules** plus **15 tricky clean negative-control manuscripts** (multi-panel totals, multi-select surveys, parenthesized `t`-stats, negated verbs, valid rounding, train/test `N` splits, valid Chinese unit conversions, corporate shaded headers under `auto` profile, etc.):

| Metric | Result | Release Gate |
|---|---:|---:|
| **Precision** | **100.00%** (49 TP / 0 FP) | ≥ 92.0% |
| **Recall** | **100.00%** (49 TP / 0 FN) | ≥ 90.0% |
| **F1 Score** | **100.00%** | — |
| **Clean Control False-Positive Rate** | **0.00%** (0 / 15) | ≤ 5.0% |

*Honesty note*: These metrics come from Reviewer0's reproducible **synthetic** 60-manuscript planted-fault suite (stored in `benchmarks/latest_results.json`) and test the 24 offline rules. Real-world manuscripts are messier—if you find a false positive or missed catch on a real paper, please open an issue with a minimal anonymized snippet so we can add it to the regression corpus. The opt-in online rule (`CITE-004`) is covered separately via mocked HTTP, SQLite cache, and offline fallback tests in `tests/test_citations.py`.

---

## CLI Reference & Exit Codes

```bash
r0 audit <doc> \
  [--data <file1.csv> <file2.xlsx> ...] \
  [--profile auto|academic|business|general] \
  [--lang auto|en|zh] \
  [--verify-citations] \
  [--out report.html] \
  [--json report.json | -] \
  [--md checklist.md] \
  [--sarif report.sarif] \
  [--disable RULE_ID ...] \
  [--strict] \
  [--no-color]
```

Project-level suppression is supported via `.reviewer0.toml`, `reviewer0.toml`, or `pyproject.toml [tool.reviewer0]`, plus inline `<!-- r0-ignore: RULE-ID -->` / `% r0-ignore: RULE-ID` comments.

| Exit Code | Meaning |
|---:|---|
| `0` | Clean (or `INFO` / non-strict `WARNING` only) |
| `1` | `WARNING` findings present with `--strict` |
| `2` | One or more `CRITICAL` findings detected |
| `3` | Input or runtime error |

Other subcommands:
- `r0 ui [--port 8765] [--no-open]` — Launch the localhost-only drag-and-drop web workbench.
- `r0 mcp` — Start the native zero-dependency stdio JSON-RPC 2.0 MCP server.
- `r0 demo [--out-dir ./reviewer0_demo] [--lang auto|en|zh] [--no-color]` — Generate sample `.docx` + `.csv` and audit outputs in seconds.
- `r0 rules [--engine math|reconcile|citations|hygiene] [--lang en|zh] [--json]` — Print the canonical 27-rule catalog.
- `r0 lang [auto|en|zh]` — View or persist the global default language across CLI, `--help`, HTML reports, Web UI, and MCP (also overridable via `REVIEWER0_LANG`).

*Note*: `--lang zh` outputs full Simplified Chinese diagnostic titles, messages, fix suggestions, terminal summaries, Markdown checklists, and HTML reports (`auto` follows detected document language). Toggling **`中文` / `EN`** in `r0 ui` live-syncs the embedded report and persists your preference globally.

---

## Native MCP Server Integration

Let Claude Code, Cursor, Codex, or any MCP client self-audit manuscripts deterministically before delivering final files. All 4 tools are **strictly read-only** (`readOnlyHint: true`, `destructiveHint: false`):

- `audit_document(doc_path, data_paths?, profile?, verify_citations?, strict?, lang?, disabled_rules?)`
- `reconcile_table_with_data(doc_path, data_path, profile?, lang?)`
- `check_citations(doc_path, verify_online?, profile?, lang?)`
- `list_rules()`

Example MCP client config:

```json
{
  "mcpServers": {
    "reviewer0": {
      "command": "r0",
      "args": ["mcp"]
    }
  }
}
```

*(If running from a virtualenv without activating it, set `"command"` to the venv executable such as `.venv/bin/r0` (or `.venv\\Scripts\\r0.exe` on Windows), or use `python` with `["-m", "reviewer0", "mcp"]`.)*

---

## Privacy & Security

- **Local by default**: Document parsing, arithmetic, reconciliation, OOXML hygiene checks, and HTML report rendering happen 100% locally.
- **No external CDN assets**: Generated HTML reports are single self-contained files with inline CSS and vanilla JS.
- **Loopback-only Web UI**: `r0 ui` binds strictly to the loopback interface (`127.0.0.1`), enforces a 25 MB upload cap, sanitizes filenames, and processes uploads inside auto-cleaned temporary directories.
- **Opt-in network calls**: Only `--verify-citations` (or `verify_online: true` in MCP) contacts CrossRef, arXiv, or OpenAlex—no document prose is transmitted, only DOI/arXiv IDs or reference title strings, and responses are cached in `~/.cache/reviewer0/citations.sqlite`.

---

## Development & Verification

```bash
pip install -e ".[dev]"
ruff check src tests benchmarks
pytest -v
python -m benchmarks.evaluate
```

CI runs the same checks across Ubuntu and Windows on Python 3.11, 3.12, and 3.13 on every push (`.github/workflows/ci.yml`), with dedicated macOS verification on releases, weekly schedules, and manual runs (`.github/workflows/ci-macos.yml`).

## Roadmap

- **v0.2.0 (Current)**: Native `.tex`/`.bib` parser (zero new runtime deps), optional `.pdf` parser (`pip install "reviewer0[pdf]"`), 27 rules (`MATH-008`, `RECON-008`), `.reviewer0.toml` / `r0-ignore` suppression, and SARIF 2.1.0 output.
- **v0.3.0 (Planned)**: GB/T 7714 & APA auto-repair suggestions, PDF layout heuristics, and real-world anonymized regression corpus.

## License

[MIT](https://github.com/Chen7514/Reviewer0/blob/master/LICENSE)
