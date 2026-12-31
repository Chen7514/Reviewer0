# Changelog

All notable changes to **Reviewer0** will be documented in this file.

## [0.2.0] - 2026-12-31

### Added
- **Native Pure-Python LaTeX (`.tex`) & BibTeX (`.bib`) Parser** (`parsers/latex_parser.py`):
  - Zero new runtime dependencies. Supports comment stripping, `\input`/`\include` expansion (with cycle guard and root-directory path-traversal guard), `\appendix` numbering (`A1`), `tabular`/`booktabs`/`\multicolumn`/`tablenotes`, `STYLE-002` vertical rule & `\rowcolor` checks, `\ref`/`\autoref`/`\cref` resolution, and exact BibTeX `cite_key` pairing.
- **Optional Native PDF (`.pdf`) Parser** (`parsers/pdf_parser.py`):
  - Installable via `pip install "reviewer0[pdf]"` (keeps base runtime dependencies strictly `python-docx` + `openpyxl`). Features ruled & 3-line (`lines`/`edges`) table extraction, bbox text filtering, recurring header/footer stripping, de-hyphenation, multi-page table stitching, and wrapped bibliography assembly.
- **Project Configuration & Rule Suppression**:
  - Added `.reviewer0.toml` / `reviewer0.toml` / `pyproject.toml [tool.reviewer0]` support (stdlib `tomllib`), CLI `--disable`, MCP `disabled_rules`, and inline `<!-- r0-ignore: RULE-ID -->` / `% r0-ignore: RULE-ID`.
- **2 New Deterministic Rules (25 → 27)**:
  - `MATH-008`: impossible or inverted confidence interval bounds.
  - `RECON-008`: abstract vs. body single-valued headline metric drift.
- **SARIF 2.1.0 Output** (`reporters/sarif_reporter.py`):
  - Export findings via `r0 audit --sarif out.sarif` for GitHub Code Scanning and VS Code integration.

### Verified
- 87/87 unit & integration tests passing, `ruff` clean, 60-manuscript benchmark at 100% Precision / 100% Recall / 0% Clean FPR.
- LaTeX `\input`/`\bibliography` path-traversal negative security test passing, real 28-page PDF blind test verified, and `build` + `twine check` passed.

## [0.1.1] - 2026-12-30

### Improved
- **Real-Paper Caption & Reference Parsing**:
  - Allow multi-sentence academic table/figure captions up to 1,200 characters (while retaining strict prose-sentence guards) and support bottom-captioned tables in `.docx` and Markdown parsers.
  - Added `ReferenceIR.year_suffix` (`a`/`b`/`c`/`d`) and hardened `_extract_reference_title()` to strip natbib citation labels, protect author initials/abbreviations, and prefer quoted or APA post-year titles — eliminating `CITE-006` author-list collisions.
- **Citation Matching & Online Verification**:
  - Expand table/figure range cross-references (`Figures 1–3`, `Tables 1-2`, `图 1—3`).
  - Support Unicode European surnames (`Künsch`, `López de Prado`), compound surname particles (`de`/`di`/`van`/`von`), multi-year/suffix lists (`2024a, b`), and co-author/single-author/`et al.` scoring disambiguation.
  - Hardened `CITE-004` `_default_http_fetch()` with `Connection: close` and single backoff retry against proxy `IncompleteRead`, and added `reference_index` to conflict evidence.
- **Engine Precision Hardening**:
  - `reconcile.py`: active-clause scoping and academic/business abbreviation synonyms (`YoY`/`QoQ`/`SD`/`Acc`/`LL`/`Rev`/`AUC`).
  - `math_check.py`: parenthetical total labels (`Total (Panel A)`, `合计（全部）`) and regression footer `MATH-006` exemptions (`R²`, `Adj. R²`, `AIC`, `BIC`, `F-stat`).
  - `hygiene.py`: LaTeX unresolved references (`[?]`, `Table ??`, `[CITATION NEEDED]`, `【待补充】`) and inline math/list bracket guards.
- **Full Bilingual EN/ZH Polish**:
  - Lossless `ZH -> EN` reporter switching via `Finding.i18n_en`, MCP `lang` parameter on `reconcile_table_with_data` and `check_citations`, complete HTML empty-state/`doc-meta` i18n, and live bilingual Web UI status/summary updates.

### Verified
- Real unmodified `arXiv:2612.18797` full-paper blind test (5 tables, 9 figures, 107 refs): dropped from **43 findings / 12 CRITICAL FPs / Score 0** to **10 findings / 0 CRITICAL FPs / Score 75**, while catching all planted stealth defects.
- 73/73 unit tests passing, `ruff` clean, 60-manuscript benchmark at 100% Precision / 100% Recall / 0% Clean FPR.

## [0.1.0] - 2026-12-30

### Added
- **4 Deterministic Engines / 25 Rules** (zero LLM API key, `decimal.Decimal` arithmetic, lightweight deps `python-docx` + `openpyxl`):
  - Engine 1 (`MATH-001`–`MATH-007`): multi-panel totals, share sums, `p`-value vs. stars, derived YoY/pp changes, statistical bounds (exempts financial `VaR`), decimal precision, regression `coef / SE` vs. `t`-stat/stars.
  - Engine 2 (`RECON-001`–`RECON-007`): bilingual prose ↔ table ↔ CSV/TSV/XLSX/JSON three-way reconciliation, direction reversal, 100× percent scale slips, scoped sample size `N`, descriptive-stats recomputation, off-by-one rounding slips, unit/magnitude slips.
  - Engine 3 (`CITE-001`–`CITE-006`): dangling Table/Figure refs, numbering gaps/duplicates/orphan floats, bidirectional numeric & EN/ZH author-year citation pairing (supports multi-item Chinese parenthetical citations), optional zero-key CrossRef/arXiv/OpenAlex verification with thread-safe SQLite cache, bibliography hygiene ratios, duplicate detection.
  - Engine 4 (`STYLE-001`–`STYLE-005`): OOXML draft colors/highlights/tracked changes/comments, profile-aware academic three-line tables, residual placeholders/broken Word fields, heading hierarchy & duplicate section IDs, mixed punctuation & unclosed brackets.
- **CLI (`reviewer0` / `r0`)**: `audit`, `ui`, `mcp`, `demo`, and `rules` subcommands with exit codes `0/1/2/3`, Windows UTF-8 stream reconfiguration, and automatic parent directory creation.
- **Self-Contained Offline HTML Report**: zero CDN, `EN / 中文` live toggle, light/dark themes, clickable severity stat cards, Print / PDF stylesheet, side-by-side red/green Diff, XSS escaping, and clipboard fallback for `file://`.
- **Localhost-Only Drag-and-Drop Web UI (`r0 ui`)**: strict `127.0.0.1` loopback binding, `Host`/`Origin` CSRF guard, 25 MB upload limit, one-click `Try Built-in Demo` (`POST /api/demo`), and `EN / 中文` toggle.
- **Native Zero-Dependency stdio MCP Server (`r0 mcp`)**: 4 strictly read-only tools (`audit_document`, `reconcile_table_with_data`, `check_citations`, `list_rules`) with bilingual rule metadata.
- **Reproducible Benchmark**: 60 bilingual synthetic manuscripts (45 planted-fault + 15 clean negative controls) achieving Precision `100%`, Recall `100%`, F1 `100%`, and Clean FPR `0%`.
- **Packaging & Distribution**: PEP 639 metadata (`pyproject.toml`), `.github/workflows/ci.yml` (Win/Linux/macOS × Python 3.11–3.13 + package build check), `Dockerfile`, `.dockerignore`, and `glama.json`.
