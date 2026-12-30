# Reviewer0 — Project Blueprint (v0.1.0 MVP)

> **Tagline (EN):** *Let Reviewer 0 roast your draft before Reviewer 2 does.*  
> **Tagline (ZH):** *在「审稿人 2 号」挑刺之前，让本地「审稿人 0 号」先把你的论文与研报拷打一遍。*

---

## 1. Product Positioning & Core Philosophy

**Reviewer0** (`reviewer0`, CLI alias `r0`) is a **zero-API-key, local-first, deterministic manuscript & report auditor**. Drop in a draft (`.docx` / `.md`; `.pdf` & `.tex` planned for v0.2.0) plus optional source tables (`.csv` / `.xlsx` / `.json`), and within seconds Reviewer0 exposes:

1. **Table arithmetic & statistical self-contradictions** (sums, percentage shares, YoY/QoQ growth, p-value vs. star mismatches, impossible bounds).
2. **Prose ↔ Table ↔ Source Data three-way mismatches** (conflicting numbers, sign flips, 100× percent scale errors, off-by-one rounding slips, contradictory sample sizes `N`).
3. **Broken cross-references & bibliography defects** (dangling `Table 4` / `图 3`, skipped numbering, uncited/missing references, optional zero-key CrossRef/OpenAlex/arXiv verification).
4. **Pre-submission Word/Markdown formatting hazards** (residual draft blue/red text, leftover highlights, unaccepted tracked changes, non-standard three-line tables, `TBD`/`待补充` placeholders).

### Non-Negotiable Engineering Principles
- **100% Deterministic & Offline-First**: Use `decimal.Decimal`, OOXML inspection, and explicit rule logic—never rely on an LLM API key for core checks. Private/unpublished manuscripts never leave disk. Network access is strictly opt-in (`--verify-citations`) using free public APIs with local SQLite caching and graceful offline fallback.
- **Precision Over Noise**: High false-positive rates kill adoption. Every rule must include explicit exemption heuristics (e.g., cumulative columns, train/test split `N` mentions, custom significance legends, rounding tolerance `±0.5 × 10^-d × n`).
- **Evidence-First Findings**: Every finding must carry a stable rule ID, severity (`CRITICAL` / `WARNING` / `INFO`), exact source location, quoted context, expected vs. observed values, and an actionable fix hint.
- **Three Surfaces From One Core**:
  1. **CLI** (`r0 audit paper.docx --data metrics.csv`) → terminal summary + self-contained HTML report / JSON / Markdown fix checklist.
  2. **Local Drag-and-Drop Web UI** (`r0 ui`) → zero-command experience for students, researchers, and analysts (`127.0.0.1` only).
  3. **Native stdio MCP Server** (`r0 mcp`) → lets Claude Code / Cursor / Gemini / DSH self-audit drafts deterministically before delivering files.

---

## 2. Target Repository Layout

```text
D:\Reviewer0\
├── PROJECT_BLUEPRINT.md        # Canonical architecture, rules, and phase milestones
├── AGENTS.md                   # Engineering conventions & verification commands
├── pyproject.toml              # PEP 621 package (Python >=3.11, entrypoints: reviewer0, r0)
├── LICENSE                     # MIT
├── .gitignore
├── README.md                   # Visual-first English README (GIF + real catches + benchmark)
├── README.zh-CN.md             # Chinese README
├── .github/workflows/ci.yml    # Win/Linux/macOS × Python 3.11/3.12/3.13 + ruff + pytest
├── src/reviewer0/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py                  # Subcommands: audit, ui, mcp, demo, benchmark
│   ├── models.py               # DocumentIR, ParagraphIR, TableIR, DataSourceIR, Finding, AuditReport
│   ├── parsers/
│   │   ├── __init__.py
│   │   ├── docx_parser.py      # python-docx + raw OOXML colors, shading, borders, track changes, comments
│   │   ├── markdown_parser.py  # Pure-Python GFM tables, headings, captions, citations, code-block masking
│   │   └── data_loader.py      # csv/tsv/xlsx(openpyxl)/json loader + numeric summary calculation
│   ├── extractors/
│   │   ├── __init__.py
│   │   └── numbers.py          # Bilingual EN/ZH numeric claim extractor (%, pp, N=, p-value, stars, direction)
│   ├── engines/
│   │   ├── __init__.py
│   │   ├── base.py             # RuleEngine protocol, AuditContext, RuleRegistry
│   │   ├── math_check.py       # Engine 1: MATH-001 .. MATH-006
│   │   ├── reconcile.py        # Engine 2: RECON-001 .. RECON-006
│   │   ├── citations.py        # Engine 3: CITE-001 .. CITE-005
│   │   └── hygiene.py          # Engine 4: STYLE-001 .. STYLE-005
│   ├── reporters/
│   │   ├── __init__.py
│   │   ├── terminal.py         # Clean ANSI/plain summary grouped by severity
│   │   ├── json_reporter.py    # Stable JSON output schema (v1)
│   │   ├── markdown_reporter.py# Actionable fix checklist for co-authors / AI agents
│   │   └── html_reporter.py    # Single-file interactive HTML report (zero external CDN)
│   ├── ui/
│   │   └── server.py           # Localhost drag-and-drop web UI (stdlib http.server or Starlette/FastAPI)
│   └── mcp_server.py           # Native stdio JSON-RPC MCP server (read-only audit tools)
├── benchmarks/
│   ├── generator.py            # Generates 50+ EN/ZH planted-fault test manuscripts + ground truth JSON
│   └── evaluate.py             # Computes per-rule Precision, Recall, F1, False-Positive Rate
├── examples/
│   ├── sample_report.docx      # Realistic demo manuscript with 8 planted real-world errors
│   ├── sample_metrics.csv      # Matching source data table
│   └── README.md
└── tests/
    ├── test_parsers.py
    ├── test_math_check.py
    ├── test_reconcile.py
    ├── test_citations.py
    ├── test_hygiene.py
    ├── test_reporters.py
    └── test_mcp.py
```

---

## 3. Unified Intermediate Representation (`models.py`)

All parsers emit a normalized `DocumentIR` so engines remain format-agnostic:

- **`DocumentIR`**:
  - `source_path: str`, `doc_type: Literal["docx", "markdown"]`, `language_hint: Literal["zh", "en", "mixed"]`
  - `paragraphs: list[ParagraphIR]` — `index`, `text`, `heading_level: int | None`, `section_path: list[str]`, `runs_meta: list[RunStyleMeta]` (font colors, highlight colors, tracked insertions/deletions, comments)
  - `tables: list[TableIR]` — `index`, `table_id: str | None` (e.g. `"1"`, `"2"`), `caption: str | None`, `note: str | None`, `headers: list[list[str]]`, `rows: list[list[CellIR]]`, `style_meta: TableStyleMeta` (vertical borders, cell shading colors, header border weights)
  - `figures: list[FigureIR]` — `figure_id: str | None`, `caption: str | None`, `paragraph_index: int`
  - `references: list[ReferenceIR]` — `index`, `raw_text`, `cite_key: str | None`, `doi: str | None`, `arxiv_id: str | None`, `year: int | None`, `authors: list[str]`, `title_guess: str | None`, `lang: Literal["zh", "en", "other"]`
- **`DataSourceIR`**:
  - `source_path: str`, `sheet_name: str | None`, `headers: list[str]`, `rows: list[dict[str, str]]`, `numeric_columns: dict[str, ColumnStats]` (count, non_null_count, mean, std, min, median, max, sum via `Decimal`).
- **`Finding`**:
  - `rule_id: str` (e.g., `RECON-001`)
  - `engine: Literal["math", "reconcile", "citations", "hygiene"]`
  - `severity: Literal["CRITICAL", "WARNING", "INFO"]`
  - `title: str`
  - `message: str`
  - `location: Location` (`paragraph_index`, `table_index`, `row`, `col`, `section`, `source_file`)
  - `evidence: dict[str, Any]` (`quoted_text`, `observed`, `expected`, `delta`, `source_cell`)
  - `suggestion: str`
  - `confidence: float` (`0.0..1.0`)

---

## 4. Complete MVP Rule Catalog (25 Deterministic Rules)

> **Profile-Aware Execution (`--profile auto|academic|business|general`)**:  
> Rules specific to academic manuscripts (such as `STYLE-002` three-line tables) auto-activate only under `academic` profile or when `auto` detects academic signals (Abstract/References/regression tables), preventing noisy false positives on corporate/business reports.

### Engine 1: Table Arithmetic & Statistical Self-Consistency (`math_check.py`)
| Rule ID | Name | Default Severity | Core Logic & Anti-False-Positive Guard |
|---|---|---|---|
| `MATH-001` | Total / Subtotal Row or Column Mismatch | `CRITICAL` | Detects `Total`/`Sum`/`合计`/`总计`/`小计` rows or columns. Segments multi-panel tables by sub-header rows so each `Total` only sums its own panel. Uses `Decimal` with rounding drift `±0.5 × 10^-d × count`. Exempts merged banner rows and ratio/rate/mean/index columns (`Mean`, `Ratio`, `PE`, `ROE`, `%`, `均值`, `指数`). |
| `MATH-002` | Percentage Share Sum ≠ 100% | `CRITICAL` / `WARNING` | Detects composition/share columns (`Share`, `Weight`, `Proportion`, `占比`, `比重`, `构成`) while excluding `Cumulative`/`累计`/`YoY`/`同比`/`增长` and multi-select survey tables (`multiple choice`, `多选`). Requires ≥2 rows and skips implausibly high sums (`>130%`) unless explicitly labeled as share/weight. |
| `MATH-003` | p-value vs. Significance Stars Contradiction | `CRITICAL` | Parses table note legend if present (default `* p<0.1, ** p<0.05, *** p<0.01`, or `* p<0.05, ** p<0.01, *** p<0.001` when declared). Flags cells where reported `p` contradicts attached asterisks. |
| `MATH-004` | Derived Change / Growth Rate Mismatch | `CRITICAL` | When table has identifiable `Base`, `Current`, and `Change`/`Diff`/`YoY`/`增幅`/`变动` columns, verifies exact difference or `(curr - base) / abs(base)` (distinguishing `%` vs `pp` 百分点). |
| `MATH-005` | Impossible Statistical Bounds / Ordering | `CRITICAL` | Flags `Min > Median` / `Median > Max` / `Min > Mean` / `Mean > Max`, negative `Std`/`SD`/`Variance`/`RMSE`/`MAE`, `|r| > 1`, `R² > 1`, `Adj R² > R²`, or probability/accuracy outside `[0, 1]` / `[0%, 100%]`. |
| `MATH-006` | Inconsistent Decimal Precision in Column | `INFO` | Flags numeric metric columns mixing disparate decimal counts (e.g., `12.3`, `12.345`, `12`) while ignoring integer count columns (`N`, `Count`, `样本量`) and `< 0.001` notation. |
| `MATH-007` | Regression `coef / SE` vs. `t-stat` / Stars Mismatch | `CRITICAL` / `WARNING` | In regression tables reporting coefficient + parenthesized standard error `(SE)` (or explicit `t`/`z` row), verifies `|coef / SE|` matches reported `t-stat` and does not blatantly contradict significance stars (uses conservative small-df margin `t_crit` buffer to avoid false alarms on small samples). |

### Engine 2: Prose ↔ Table ↔ Source Data Three-Way Reconciliation (`reconcile.py`)
| Rule ID | Name | Default Severity | Core Logic & Anti-False-Positive Guard |
|---|---|---|---|
| `RECON-001` | Prose vs. Referenced Table Value Conflict | `CRITICAL` | Masks calendar years (`1990–2035`), dates, section/table/figure labels, and citation indices before linking prose metrics near `Table X` / `表 X` (plus entity/column tokens) to cells in `TableIR`. Flags numeric mismatch beyond rounding tolerance. |
| `RECON-002` | Sign Flip / Direction Reversal | `CRITICAL` | Detects directional verbs (`increased`/`rose`/`grew`/`上升`/`增长`/`高于` vs. `decreased`/`fell`/`declined`/`下降`/`降低`/`低于`) contradicting the sign of the matched table/source value (ignores negation scopes like `did not increase` / `未下降`). |
| `RECON-003` | 100× Percent Scale Slip | `CRITICAL` | Catches classic decimal-vs-percent slips where `observed ≈ expected × 100` or `observed ≈ expected / 100` (e.g., writing `0.15%` when CSV stores `0.15` meaning `15%`). |
| `RECON-004` | Sample Size (`N`) Contradiction | `CRITICAL` | Extracts document-wide sample sizes (`N = 560`, `样本量 560`, `共 701 个交易日`) and compares within the same scope class (`observations` vs `entities/firms` vs `train/test/val` subsets) plus attached CSV row counts. Never cross-compares `train N` against `total N` or `firms` against `observations`. |
| `RECON-005` | Document Table vs. External CSV/XLSX Mismatch | `CRITICAL` | Auto-aligns document tables with attached `.csv`/`.xlsx`/`.json` files by normalized header + row key matching (plus descriptive-stats verification against raw CSV column mean/std/min/max/count). Reports cell-by-cell side-by-side diff. |
| `RECON-006` | Off-by-One Rounding Discrepancy | `WARNING` | Distinguishes valid coarser rounding (`12.34%` → `12.3%`: pass) from wrong rounding (`12.36%` → `12.3%`: `WARNING`) so authors get high signal without noisy false alarms. |
| `RECON-007` | Unit / Magnitude Scale Slip (`bps`/`%`, `万`/`亿`, `M`/`B`) | `CRITICAL` | Checks table header/caption unit declarations (`(万元)`, `(亿元)`, `($M)`, `($B)`, `(bps)`) against prose units referencing that table, catching `10×`/`100×`/`1,000×`/`10,000×` unit-conversion slips. |

### Engine 3: Cross-References & Citation Integrity (`citations.py`)
| Rule ID | Name | Default Severity | Core Logic & Anti-False-Positive Guard |
|---|---|---|---|
| `CITE-001` | Dangling Table / Figure Cross-Reference | `CRITICAL` | Flags body text referencing `Table 4` / `表 4` / `Fig. 3` / `图 3` that does not exist among parsed captions (supports Appendix prefixes like `Table A1` / `表 A1`). |
| `CITE-002` | Numbering Gap, Duplicate, or Orphan Float | `WARNING` | Flags non-monotonic numbering (`Table 1` → `Table 3`), duplicate IDs (`图 2` twice), or tables/figures never referenced in prose. |
| `CITE-003` | In-Text Citation ↔ Bibliography Pairing | `CRITICAL` / `WARNING` | Masks code blocks, inline math (`$...$`), and array indexing (`arr[1]`) before parsing numeric (`[1]`, `[2-5]`, `[1, 3]`) and Author-Year (`(Smith et al., 2024)`, `张三等 (2023)`) citations. Flags cited-but-missing (`CRITICAL`) and listed-but-uncited (`WARNING`). |
| `CITE-004` | Online Reference Verification (Opt-In, Zero-Key) | `CRITICAL` / `WARNING` | Enabled via `--verify-citations`. Checks DOIs and titles against free CrossRef / OpenAlex / arXiv APIs with local SQLite cache (`~/.cache/reviewer0/citations.sqlite`). Catches fake DOIs and severe title/year/author mismatches; degrades gracefully to `INFO` if offline. |
| `CITE-005` | Bibliography Hygiene & Composition Summary | `INFO` / `WARNING` | Checks missing year/author/malformed GB/T 7714 or APA entries, and emits an `INFO` summary metric: total refs, EN vs. ZH ratio, recent-5-year ratio. |
| `CITE-006` | Duplicate Bibliography Entries | `WARNING` | Detects duplicate DOIs or normalized `(title, year)` collisions inside the References section (common after merging co-author drafts). |

### Engine 4: Pre-Submission Formatting & Document Hygiene (`hygiene.py`)
| Rule ID | Name | Default Severity | Core Logic & Anti-False-Positive Guard |
|---|---|---|---|
| `STYLE-001` | Residual Draft Styling / Tracked Changes (`.docx`) | `WARNING` / `CRITICAL` | Inspects OOXML `<w:color>`, `<w:highlight>`, `<w:shd>`, `<w:ins>`, `<w:del>`, and `<w:commentReference>`. **Exempts hyperlinks (`<w:hyperlink>`), heading/title styles, and uniform theme colors**; flags anomalous body-text colored draft notes, leftover highlights, unaccepted tracked changes (`CRITICAL`), and unresolved comments. |
| `STYLE-002` | Academic Three-Line Table Violations (`.docx`) | `WARNING` | **Active in `academic` profile (or auto-detected academic papers only).** Inspects `<w:tblBorders>` and `<w:tcBorders>`/`<w:shd>` to flag vertical borders and leftover colored cell shading. |
| `STYLE-003` | Residual Placeholders & Broken Word Fields | `CRITICAL` | Detects `TBD`, `TODO`, `FIXME`, `XXX`, `待补充`, `待定`, `[此处插图]`, `Error! Reference source not found.`, `错误!未找到引用源。` (ignores code blocks). |
| `STYLE-004` | Heading Hierarchy Skip & Duplicate Section IDs | `WARNING` | Detects skipped heading levels (`H1` → `H3`) and duplicate numbered section titles (`3.2` appearing twice). |
| `STYLE-005` | Mixed Punctuation & Unclosed Brackets | `INFO` / `WARNING` | Catches unclosed `()`/`（）`/`[]`/`「」`, and stray ASCII `,`/`.` inside Chinese sentences while strictly masking numbers (`12.3%`), URLs, English phrases/citations, and code spans. |

---

## 5. CLI, HTML Report, Web UI & MCP Contracts

### CLI (`reviewer0` / `r0`)
- `r0 audit <doc> [--data <csv/xlsx/json> ...] [--profile auto|academic|business|general] [--out report.html] [--json report.json] [--md checklist.md] [--verify-citations] [--strict] [--lang auto|en|zh]`
  - Exit codes: `0` (clean / INFO only), `1` (WARNING found when `--strict`), `2` (CRITICAL findings found), `3` (runtime/input error).
- `r0 ui [--port 8765] [--no-open]` — Launches localhost-only drag-and-drop workbench.
- `r0 mcp` — Starts stdio MCP server exposing read-only tools:
  - `audit_document(doc_path, data_paths?, verify_citations?, strict?)`
  - `reconcile_table_with_data(doc_path, data_path)`
  - `check_citations(doc_path, verify_online?)`
  - `list_rules()`
- `r0 demo [--out-dir ./reviewer0_demo]` — Generates a realistic sample `.docx` + `.csv` and runs an instant audit so new users see the magic in 5 seconds.

### Self-Contained Interactive HTML Report
- Single `.html` file (embedded CSS + vanilla JS, zero CDN calls, works completely offline).
- Sections:
  1. **Executive Roast Header**: Readiness Score (0–100), Reviewer 0 verdict badge (`REJECTED BY REVIEWER 0` / `MAJOR REVISION` / `READY FOR REVIEWER 2`), severity counters (`CRITICAL`, `WARNING`, `INFO`), document & data summary.
  2. **Interactive Filter Bar**: Filter by engine (`Math`, `Reconcile`, `Citations`, `Hygiene`), severity, or search keyword.
  3. **Side-by-Side Evidence Cards**: Highlighted prose snippet vs. table/CSV observed vs. expected values with exact delta and copyable fix suggestion.
  4. **One-Click Copy Markdown Checklist**: Copy all unresolved issues to send to co-authors or paste into an AI editor.

---

## 6. Execution Phases & Acceptance Criteria

### Phase 1: Foundation + Parsers + Engines 1 & 4
- Initialize git repo, `pyproject.toml` (ultra-light runtime deps: `python-docx`, `openpyxl`; stdlib `urllib` + `ThreadPoolExecutor` for opt-in citation lookups; zero `pandas`/`torch` bloat), dev deps (`pytest`, `ruff`), `.gitignore`, `LICENSE`.
- Implement `models.py`, `docx_parser.py`, `markdown_parser.py`, `data_loader.py`, `numbers.py`.
- Implement Engine 1 (`MATH-001..007`) and Engine 4 (`STYLE-001..005`).
- Implement `cli.py` (`audit` + terminal/JSON/Markdown output) and full unit test suite.
- **Gate**: `pytest` 100% pass, `ruff check` 0 errors, `r0 audit` runs cleanly on sample `.docx` and `.md`.

### Phase 2: Flagship Engines 2 & 3
- Implement Engine 2 (`RECON-001..007`: prose ↔ table ↔ external CSV/XLSX alignment, unit/magnitude checks & descriptive-stats reconciliation).
- Implement Engine 3 (`CITE-001..006`: cross-refs, numeric & author-year bibliography pairing, duplicate bibliography check, opt-in CrossRef/OpenAlex/arXiv verification with SQLite cache & offline fallback).
- **Gate**: Full 25-rule test suite green; offline mode verified to never hang or crash.

### Phase 3: Visual HTML Report + Local UI + 50-Doc Planted-Fault Benchmark (Antigravity)
- Build high-craft self-contained HTML report (`html_reporter.py`) and localhost drag-and-drop UI (`ui/server.py`).
- Build `benchmarks/generator.py` & `benchmarks/evaluate.py` generating **50+ bilingual synthetic manuscripts** (mix of academic papers and financial reports with planted faults + clean negative controls).
- Tune heuristics until benchmark hits **Precision ≥ 92%**, **Recall ≥ 90%**, and **False-Positive Rate ≤ 5%** on clean controls.
- **Gate**: Automated benchmark report saved and reproducible via `python -m benchmarks.evaluate`.

### Phase 4: MCP Server + Packaging + CI + Visual Demo Assets (Antigravity)
- Implement `mcp_server.py` (stdio JSON-RPC, read-only tool annotations) + integration tests.
- Add `.github/workflows/ci.yml` (Windows/Linux/macOS × Python 3.11–3.13) + `examples/` realistic demo + `r0 demo`.
- Capture crisp light/dark screenshots and a <=10s demo GIF of the drag-and-drop UI & HTML report via local browser automation.
- **Gate**: All CI checks green locally; `uvx --from . r0 demo` works cleanly.

### Phase 5: Launch Positioning, Bilingual README & Distribution (Gemini Web + User)
- Craft high-converting `README.md` + `README.zh-CN.md` (hero GIF, real-world catch comparison table, competitor matrix, benchmark results, 3-line quickstart).
- Publish to GitHub + PyPI + Glama MCP directory, then execute staggered launch posts (Hacker News Show HN, Reddit, V2EX, Ruanyifeng Weekly, Juejin, Xiaohongshu).
