"""Positive (faulty) and negative (clean edge-case) unit tests for MATH-001 .. MATH-007."""

from __future__ import annotations

from reviewer0.engines.base import run_audit
from reviewer0.engines.math_check import MathCheckEngine
from reviewer0.parsers.markdown_parser import parse_markdown_text


def _run_math(md: str):
    doc = parse_markdown_text(md)
    return run_audit(doc, engines=[MathCheckEngine()]).findings


# --- MATH-001: Total / Subtotal ---

def test_math001_detects_wrong_row_and_column_total() -> None:
    md = """Table 1. Revenue Breakdown
| Region | Q1 | Q2 | Total |
| --- | --- | --- | --- |
| North | 100 | 120 | 220 |
| South | 80 | 90 | 185 |
| Total | 190 | 210 | 405 |
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-001"]
    assert len(findings) >= 2


def test_math001_clean_multipanel_and_rounding_tolerance() -> None:
    md = """Table 1. Multi-panel with rounding tolerance & non-summable Mean
| Item | Revenue | Mean |
| --- | --- | --- |
| Panel A | | |
| A1 | 10.4 | 5.2 |
| A2 | 10.4 | 6.1 |
| Total | 20.9 | 5.6 |
| Panel B | | |
| B1 | 30.0 | 8.0 |
| B2 | 20.0 | 4.0 |
| Total | 50.0 | 6.0 |
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-001"]
    assert findings == []


# --- MATH-002: Share sum != 100% ---

def test_math002_detects_share_not_100() -> None:
    md = """Table 2. Portfolio Weight
| Asset | 占比 (%) |
| --- | --- |
| Equity | 45.0% |
| Bond | 40.0% |
| Cash | 22.0% |
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-002"]
    assert len(findings) == 1


def test_math002_exempts_multiselect_and_cumulative() -> None:
    md = """Table 2. Survey Responses
| Option | Share (%) | Cumulative (%) |
| --- | --- | --- |
| Opt A | 65% | 65% |
| Opt B | 55% | 120% |

Note: Multiple choice survey; respondents may select all that apply.
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-002"]
    assert findings == []


# --- MATH-003: p-value vs stars ---

def test_math003_detects_contradictory_stars_with_custom_legend() -> None:
    md = """Table 3. Hypothesis Tests
| Variable | Coef | p-value |
| --- | --- | --- |
| X1 | 0.45** | 0.082 |
| X2 | 0.91*** | 0.002 |

Note: * p < 0.05, ** p < 0.01, *** p < 0.001.
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-003"]
    assert len(findings) == 2


def test_math003_clean_matching_stars() -> None:
    md = """Table 3. Hypothesis Tests
| Variable | Coef | p-value |
| --- | --- | --- |
| X1 | 0.45* | 0.082 |
| X2 | 0.91*** | 0.002 |

Note: * p < 0.10, ** p < 0.05, *** p < 0.01.
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-003"]
    assert findings == []


# --- MATH-004: Derived change / growth ---

def test_math004_detects_wrong_yoy_and_pp_change() -> None:
    md = """Table 4. YoY Performance
| Metric | 2024 | 2025 | YoY Growth (%) |
| --- | --- | --- | --- |
| Revenue | 100 | 120 | 15.0% |
| Profit | 50 | 60 | 20.0% |
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-004"]
    assert len(findings) == 1
    assert findings[0].evidence["row_label"] == "Revenue"


def test_math004_clean_percentage_points() -> None:
    md = """Table 4. Margin Change
| Metric | 2024 | 2025 | Change (pp) |
| --- | --- | --- | --- |
| Gross Margin | 32.5% | 35.0% | +2.5 pp |
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-004"]
    assert findings == []


# --- MATH-005: Impossible statistical bounds ---

def test_math005_detects_ordering_negative_sd_and_adj_r2() -> None:
    md = """Table 5. Descriptive Stats
| Var | Min | Mean | Max | SD | R2 |
| --- | --- | --- | --- | --- | --- |
| Ret | 0.50 | 0.20 | 0.80 | -0.12 | 1.15 |

Table 6. Regression Fit
| Metric | Model 1 |
| --- | --- |
| R² | 0.412 |
| Adj. R² | 0.435 |
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-005"]
    assert len(findings) == 4


def test_math005_clean_stats() -> None:
    md = """Table 5. Descriptive Stats
| Var | Min | Mean | Max | SD | R2 |
| --- | --- | --- | --- | --- | --- |
| Ret | -0.15 | 0.02 | 0.18 | 0.05 | 0.42 |
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-005"]
    assert findings == []


# --- MATH-006: Inconsistent decimal precision ---

def test_math006_detects_mixed_decimals_and_ignores_count_col() -> None:
    md = """Table 7. Precision Check
| Model | N | RMSE |
| --- | --- | --- |
| OLS | 560 | 0.12 |
| RF | 560 | 0.1234 |
| MLP | 560 | 1 |
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-006"]
    assert len(findings) == 1
    assert findings[0].evidence["column"] == "RMSE"


def test_math006_clean_uniform_decimals() -> None:
    md_clean = """Table 7. Uniform Precision
| Model | N | RMSE |
| --- | --- | --- |
| OLS | 560 | 0.123 |
| RF | 560 | 0.118 |
| MLP | 560 | 0.115 |
"""
    findings = [f for f in _run_math(md_clean) if f.rule_id == "MATH-006"]
    assert findings == []


# --- MATH-007: Regression coef / SE vs t-stat / stars ---

def test_math007_detects_bad_tstat_and_stacked_stars() -> None:
    md = """Table 8. OLS Explicit Columns
| Variable | Coef | SE | t-stat |
| --- | --- | --- | --- |
| Alpha | 0.200*** | 0.250 | 3.10 |

Table 9. Stacked Regression
| Variable | (1) |
| --- | --- |
| Beta | 0.150*** |
| | (0.200) |

Note: Standard errors in parentheses. * p < 0.1, ** p < 0.05, *** p < 0.01.
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-007"]
    assert len(findings) == 3  # explicit t-stat mismatch + explicit stars mismatch + stacked stars mismatch


def test_math007_exempts_parenthesized_tstats() -> None:
    md = """Table 9. Stacked Regression with t-stats in parentheses
| Variable | (1) |
| --- | --- |
| Beta | 0.150*** |
| | (3.45) |

Note: t-statistics in parentheses. * p < 0.1, ** p < 0.05, *** p < 0.01.
"""
    findings = [f for f in _run_math(md) if f.rule_id == "MATH-007"]
    assert findings == []


def test_math005_exempts_financial_var_and_math001_clean_tolerance() -> None:
    from decimal import Decimal

    md = """Table 1. Risk Metrics
| Portfolio | VaR | Variance |
| --- | --- | --- |
| Equity | -2.35% | -0.04 |

Table 2. Totals
| Item | Rev |
| --- | --- |
| A | 120 |
| B | 95 |
| Total | 230 |
"""
    findings = _run_math(md)
    m5 = [f for f in findings if f.rule_id == "MATH-005"]
    assert len(m5) == 1
    assert m5[0].evidence["column"] == "Variance"

    m1 = [f for f in findings if f.rule_id == "MATH-001"]
    assert len(m1) == 1
    assert m1[0].evidence["tolerance"] == Decimal("1.5")
