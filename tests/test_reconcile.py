"""Positive (faulty) and negative (clean edge-case) unit tests for RECON-001 .. RECON-007."""

from __future__ import annotations

from pathlib import Path

from reviewer0.engines.base import run_audit
from reviewer0.engines.reconcile import ReconcileEngine
from reviewer0.parsers.data_loader import load_data_sources
from reviewer0.parsers.markdown_parser import parse_markdown_text


def _run_recon(md: str, data_paths: list[Path] | None = None):
    doc = parse_markdown_text(md)
    sources = load_data_sources(data_paths) if data_paths else []
    return run_audit(doc, sources, engines=[ReconcileEngine()]).findings


# --- RECON-001: Prose vs Table Conflict ---

def test_recon001_detects_prose_table_conflict_en_and_zh() -> None:
    md = """# Results

As shown in Table 1, Revenue growth reached 15.3%.

Table 1. Performance Summary
| Metric | Growth |
| --- | --- |
| Revenue | 13.5% |
| Profit | 8.2% |

如表 2 所示，沪深300的RMSE为 0.142。

表 2 模型误差
| 指数 | RMSE |
| --- | --- |
| 沪深300 | 0.124 |
"""
    findings = [f for f in _run_recon(md) if f.rule_id == "RECON-001"]
    assert len(findings) == 2


def test_recon001_clean_when_matching_and_ignores_years() -> None:
    md = """# Results

In 2024, as shown in Table 1, Revenue growth reached 13.5%.

Table 1. Performance Summary
| Metric | Growth |
| --- | --- |
| Revenue | 13.5% |
"""
    findings = _run_recon(md)
    assert findings == []


# --- RECON-002: Sign Flip / Direction Reversal ---

def test_recon002_detects_direction_reversal_and_exempts_negation() -> None:
    md = """# Analysis

As shown in Table 1, Operating Profit increased by 5.2%.

However, as shown in Table 1, Operating Profit did not increase by 5.2% in Q4.

如表 1 所示，净利润上升了 5.2%。

Table 1. Financial Changes
| Metric | YoY Change |
| --- | --- |
| Operating Profit | -5.2% |
| 净利润 | -5.2% |
"""
    findings = [f for f in _run_recon(md) if f.rule_id == "RECON-002"]
    assert len(findings) == 2  # EN affirmative + ZH affirmative; EN negated exempt


def test_recon002_clean_when_downward_verb_matches_negative_table() -> None:
    md = """# Analysis

As shown in Table 1, Operating Profit fell by 5.2%.

Table 1. Financial Changes
| Metric | YoY Change |
| --- | --- |
| Operating Profit | -5.2% |
"""
    findings = _run_recon(md)
    assert findings == []


# --- RECON-003: 100x Percent Scale Slip ---

def test_recon003_detects_100x_slip_in_prose_and_csv(tmp_path: Path) -> None:
    csv_path = tmp_path / "perf.csv"
    csv_path.write_text("Model,Accuracy\nRF,0.852\nMLP,0.810\n", encoding="utf-8")

    md = """# Evaluation

As shown in Table 1, RF Accuracy was 0.852%.

Table 1. Model Accuracy
| Model | Accuracy |
| --- | --- |
| RF | 85.2% |
| MLP | 0.81% |
"""
    findings = [f for f in _run_recon(md, [csv_path]) if f.rule_id == "RECON-003"]
    assert len(findings) == 2  # prose 0.852% vs table 85.2%, and table MLP 0.81% vs CSV 0.810 (81.0%)


def test_recon003_clean_valid_decimal_to_percent_conversion(tmp_path: Path) -> None:
    csv_path = tmp_path / "perf.csv"
    csv_path.write_text("Model,Accuracy\nRF,0.852\nMLP,0.810\n", encoding="utf-8")

    md = """# Evaluation

Table 1. Model Accuracy
| Model | Accuracy |
| --- | --- |
| RF | 85.2% |
| MLP | 81.0% |
"""
    findings = _run_recon(md, [csv_path])
    assert findings == []


# --- RECON-004: Sample Size (N) Contradiction ---

def test_recon004_detects_total_n_conflict_and_exempts_train_test_split() -> None:
    md = """# Data

Our dataset covers a total of 701 trading days (N = 701).

The training set uses N = 560 observations, and the test set uses N = 141 observations.

In Section 4, we evaluate all N = 695 observations in the full sample.
"""
    findings = [f for f in _run_recon(md) if f.rule_id == "RECON-004"]
    assert len(findings) == 1
    assert set(findings[0].evidence["values"]) == {695, 701}


def test_recon004_detects_raw_csv_row_count_mismatch(tmp_path: Path) -> None:
    raw_csv = tmp_path / "daily_returns.csv"
    rows = ["date,ret"] + [f"2025-01-{i:02d},0.01" for i in range(1, 26)]
    raw_csv.write_text("\n".join(rows) + "\n", encoding="utf-8")

    md = "# Data\n\nOur full sample consists of 30 observations.\n"
    findings = [f for f in _run_recon(md, [raw_csv]) if f.rule_id == "RECON-004"]
    assert len(findings) == 1
    assert findings[0].evidence["dataset_rows"] == 25


# --- RECON-005: Table vs External CSV (Direct & Descriptive Stats) ---

def test_recon005_direct_alignment_and_descriptive_stats_recomputation(tmp_path: Path) -> None:
    metrics_csv = tmp_path / "metrics.csv"
    metrics_csv.write_text("Model,RMSE,MAE\nOLS,0.145,0.110\nRF,0.121,0.095\n", encoding="utf-8")

    raw_csv = tmp_path / "raw.csv"
    raw_csv.write_text("ret\n10\n20\n30\n40\n", encoding="utf-8")

    md = """# Results

Table 1. Forecast Errors
| Model | RMSE | MAE |
| --- | --- | --- |
| OLS | 0.145 | 0.110 |
| RF | 0.199 | 0.095 |

Table 2. Descriptive Statistics
| Variable | N | Mean | Min | Max |
| --- | --- | --- | --- | --- |
| ret | 4 | 29.00 | 10.00 | 40.00 |
"""
    findings = [f for f in _run_recon(md, [metrics_csv, raw_csv]) if f.rule_id == "RECON-005"]
    assert len(findings) == 2  # RF RMSE 0.199 vs 0.121, and ret Mean 29.00 vs 25.00


# --- RECON-006: Off-by-One Rounding Discrepancy ---

def test_recon006_distinguishes_valid_rounding_from_rounding_slip() -> None:
    md = """# Summary

As shown in Table 1, Alpha is 12.3% while Beta is 12.3%.

Table 1. Precise Rates
| Asset | Rate |
| --- | --- |
| Alpha | 12.34% |
| Beta | 12.36% |
"""
    findings = _run_recon(md)
    assert len(findings) == 1
    assert findings[0].rule_id == "RECON-006"
    assert findings[0].evidence["expected_rounded"] == "12.4"


# --- RECON-007: Unit / Magnitude Scale Slip ---

def test_recon007_detects_unit_slip_and_allows_valid_conversion() -> None:
    md = """# Financials

如表 1 所示，华东区营收达到 12.5亿元，而华南区营收折合 1.25亿元。

表 1 区域营收（单位：万元）
| 区域 | 营收 (万元) |
| --- | --- |
| 华东区 | 12.5 |
| 华南区 | 12500 |

As shown in Table 2, Spread widened to 1.5%.

Table 2. Credit Spread
| Bond | Spread (bps) |
| --- | --- |
| CorpA | 1.5 |
"""
    findings = [f for f in _run_recon(md) if f.rule_id == "RECON-007"]
    # 华东区 12.5万元 -> 12.5亿元 (SLIP) & CorpA 1.5bps -> 1.5% (SLIP); 华南区 12500万元 -> 1.25亿元 (VALID!)
    assert len(findings) == 2


def test_recon004_zh_generic_count_words_do_not_false_positive() -> None:
    md = "# 数据\n\n本文样本共有 701 个交易日。全文共 38 篇文献，包含 19 个特征。\n"
    findings = [f for f in _run_recon(md) if f.rule_id == "RECON-004"]
    assert findings == []


def test_recon002_cross_clause_isolation_and_yoy_synonym() -> None:
    clean_md = """# Results

As shown in Table 1, Volatility fell by 2.0% year-over-year, while Momentum incurred a fee of 18.5 bps.

Table 1. Strategy Summary
| Strategy | YoY Growth (%) | Fee (bps) |
| --- | --- | --- |
| Volatility | -2.0% | 9.5 |
| Momentum | 18.0% | 18.5 |
"""
    assert _run_recon(clean_md) == []

    faulty_md = """# Results

As shown in Table 1, Volatility rose by 2.0% year-over-year, while Momentum incurred a fee of 18.5%.

Table 1. Strategy Summary
| Strategy | YoY Growth (%) | Fee (bps) |
| --- | --- | --- |
| Volatility | -2.0% | 9.5 |
| Momentum | 18.0% | 18.5 |
"""
    findings = _run_recon(faulty_md)
    rule_ids = {f.rule_id for f in findings}
    assert "RECON-002" in rule_ids
    assert "RECON-007" in rule_ids
