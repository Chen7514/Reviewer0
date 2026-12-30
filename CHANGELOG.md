# Changelog

All notable changes to **Reviewer0** will be documented in this file.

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
