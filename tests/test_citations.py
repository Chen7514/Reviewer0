"""Positive (faulty) and negative (clean edge-case) unit tests for CITE-001 .. CITE-006."""

from __future__ import annotations

import json
from pathlib import Path

from reviewer0.engines.base import run_audit
from reviewer0.engines.citations import CitationsEngine
from reviewer0.models import Severity
from reviewer0.parsers.markdown_parser import parse_markdown_text


def _run_cite(
    md: str,
    *,
    verify: bool = False,
    fetcher=None,
    cache_path: Path | None = None,
):
    doc = parse_markdown_text(md)
    eng = CitationsEngine(http_fetcher=fetcher, cache_path=cache_path)
    return run_audit(doc, verify_citations=verify, engines=[eng]).findings


# --- CITE-001 & CITE-002: Float cross-references, gaps, duplicates, orphans ---

def test_cite001_and_cite002_dangling_gap_duplicate_orphan() -> None:
    md = """# Results

As shown in Table 1 and Table 4, the model converges quickly. See Fig. 2 for details.

Table 1. Main Metrics
| Model | RMSE |
| --- | --- |
| OLS | 0.12 |

Table 3. Extra Metrics
| Model | RMSE |
| --- | --- |
| RF | 0.10 |

Figure 1. Architecture Overview
"""
    findings = _run_cite(md)
    ids = [f.rule_id for f in findings]
    # Table 4 & Fig. 2 are dangling (CITE-001)
    assert ids.count("CITE-001") == 2
    # Table 2 missing gap, Table 3 orphan, Figure 1 orphan (CITE-002)
    assert ids.count("CITE-002") >= 3


def test_cite001_and_cite002_clean_with_appendix_tables() -> None:
    md = """# Results

Results appear in Table 1, Table A1, and Figure 1.

Table 1. Main Results
| A | B |
| --- | --- |
| 1 | 2 |

Table A1. Appendix Robustness
| A | B |
| --- | --- |
| 3 | 4 |

Figure 1. Loss Curve
"""
    findings = [f for f in _run_cite(md) if f.rule_id in {"CITE-001", "CITE-002"}]
    assert findings == []


# --- CITE-003: In-text citations <-> Bibliography pairing ---

def test_cite003_numeric_and_author_year_en_zh_pairing() -> None:
    md = """# Literature

Prior studies [1, 3] and array access `arr[99]` or x[88] show strong patterns.
Also see Smith (2024), 张三等（2023）, and Ghost (2025).

## References

[1] Smith, J. (2024). Deterministic Paper Auditing. Journal of Verification.
[2] Lee, K. (2022). Uncited Background Work. Review of Finance.
[3] 张三, 李四. (2023). 金融计量实证方法研究. 经济研究.
"""
    findings = [f for f in _run_cite(md) if f.rule_id == "CITE-003"]
    # Ghost (2025) missing (CRITICAL); [2] Lee uncited (WARNING); arr[99] and x[88] ignored!
    crits = [f for f in findings if f.severity == Severity.CRITICAL]
    warns = [f for f in findings if f.severity == Severity.WARNING]
    assert len(crits) == 1
    assert "Ghost" in crits[0].message
    assert len(warns) == 1
    assert "Reference #2" in warns[0].message


def test_cite003_clean_matched_ranges() -> None:
    md = """# Intro

Multiple works [1-3] establish the baseline.

## References

[1] Alpha, A. (2021). First Study on Forecasting Returns.
[2] Beta, B. (2022). Second Study on Market Volatility.
[3] Gamma, C. (2023). Third Study on Risk Controls.
"""
    findings = [f for f in _run_cite(md) if f.rule_id == "CITE-003"]
    assert findings == []


def test_cite003_zh_narrative_strips_leading_prepositions() -> None:
    md = """# 实证设计

基于张三等（2023）的方法，并参考李明（2024）的检验框架。

## 参考文献

[1] 张三, 王五. (2023). 沪深300波动率建模研究. 金融研究.
[2] 李明. (2024). 资本市场风险度量实证分析. 经济研究.
"""
    findings = [f for f in _run_cite(md) if f.rule_id == "CITE-003"]
    assert findings == []


# --- CITE-005 & CITE-006: Hygiene summary & duplicates ---

def test_cite005_and_cite006_hygiene_ratios_and_duplicates() -> None:
    md = """# Body

See [1], [2], [3], [4].

## References

[1] Smith, J. (2024). Deterministic Auditing of Financial Reports. DOI: 10.1000/abc.1
[2] Smith, J. (2024). Deterministic Auditing of Financial Reports. DOI: 10.1000/abc.1
[3] 张三. (2023). 中国股市波动率预测研究. 金融研究.
[4] Incomplete Entry Without Year
"""
    findings = _run_cite(md)
    cite006 = [f for f in findings if f.rule_id == "CITE-006"]
    assert len(cite006) == 1

    cite005_summary = [f for f in findings if f.rule_id == "CITE-005" and f.severity == Severity.INFO]
    assert len(cite005_summary) == 1
    assert cite005_summary[0].evidence["total"] == 4
    assert cite005_summary[0].evidence["zh_count"] == 1

    cite005_warns = [f for f in findings if f.rule_id == "CITE-005" and f.severity == Severity.WARNING]
    assert len(cite005_warns) >= 1


# --- CITE-004: Opt-in online verification with SQLite cache & offline fallback ---

def test_cite004_online_verification_fake_doi_mismatch_and_cache(tmp_path: Path) -> None:
    call_count = 0

    def mock_fetcher(url: str, timeout: float) -> tuple[int, str]:
        nonlocal call_count
        call_count += 1
        if "10.1000%2Ffake.404" in url:
            return (404, "Resource not found.")
        if "10.1000%2Fwrong.title" in url:
            return (
                200,
                json.dumps(
                    {
                        "message": {
                            "title": ["Quantum Mechanics of Banana Peels"],
                            "issued": {"date-parts": [[2024]]},
                        }
                    }
                ),
            )
        if "10.1000%2Freal.ok" in url:
            return (
                200,
                json.dumps(
                    {
                        "message": {
                            "title": ["Deterministic Auditing of Empirical Reports"],
                            "issued": {"date-parts": [[2024]]},
                        }
                    }
                ),
            )
        return (404, "")

    md = """# Body

See [1], [2], [3].

## References

[1] Doe, J. (2024). Fabricated Reference Paper. DOI: 10.1000/fake.404
[2] Roe, A. (2024). Empirical Asset Pricing Methods. DOI: 10.1000/wrong.title
[3] Smith, B. (2024). Deterministic Auditing of Empirical Reports. DOI: 10.1000/real.ok
"""
    cache_db = tmp_path / "cite_cache.sqlite"
    findings_1 = _run_cite(md, verify=True, fetcher=mock_fetcher, cache_path=cache_db)
    cite004_1 = [f for f in findings_1 if f.rule_id == "CITE-004"]
    assert len(cite004_1) == 2
    assert call_count == 3

    # Second run MUST hit SQLite cache with zero extra HTTP calls
    findings_2 = _run_cite(md, verify=True, fetcher=mock_fetcher, cache_path=cache_db)
    cite004_2 = [f for f in findings_2 if f.rule_id == "CITE-004"]
    assert len(cite004_2) == 2
    assert call_count == 3


def test_cite004_offline_graceful_fallback(tmp_path: Path) -> None:
    def offline_fetcher(url: str, timeout: float) -> tuple[int, str]:
        raise TimeoutError("Network unreachable")

    md = """# Body

See [1].

## References

[1] Smith, B. (2024). Deterministic Auditing of Empirical Reports. DOI: 10.1000/real.ok
"""
    findings = _run_cite(
        md,
        verify=True,
        fetcher=offline_fetcher,
        cache_path=tmp_path / "offline.sqlite",
    )
    cite004 = [f for f in findings if f.rule_id == "CITE-004"]
    assert len(cite004) == 1
    assert cite004[0].severity == Severity.INFO
    assert "offline" in cite004[0].title.lower()
