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
另参见 Fama 与 French（1993）、Gu、Kelly 与 Xiu（2020）以及 Ariyo 等（2014）。

## 参考文献

[1] 张三, 王五. (2023). 沪深300波动率建模研究. 金融研究.
[2] 李明. (2024). 资本市场风险度量实证分析. 经济研究.
[3] Fama, E. F., & French, K. R. (1993). Common risk factors in returns. Journal of Financial Economics.
[4] Gu, S., Kelly, B., & Xiu, D. (2020). Empirical asset pricing via machine learning. RFS.
[5] Ariyo, A. A., et al. (2014). Stock price prediction using ARIMA. UKSim.
"""
    findings = [f for f in _run_cite(md) if f.rule_id == "CITE-003"]
    assert findings == []


def test_cite003_first_author_priority_doi_year_and_zh_cue_prefix() -> None:
    md = """# Literature

Recent evidence comes from Avramov 等（2023）、Sezer 等（2020）和 Kelly 与 Xiu（2023）。
显著性判断以多重校正后的结果为准（另见 Romano 与 Wolf, 2005）。

## References

[1] Avramov, D., Cheng, S., & Metzker, L. (2023). Machine learning vs. economic restrictions. Management Science, 69(5), 2587–2619. https://doi.org/10.1287/mnsc.2022.4449
[2] Jiang, J., Kelly, B., & Xiu, D. (2023). (Re-)Imag(in)ing price trends. Journal of Finance, 78(6), 3193–3249. https://doi.org/10.1111/jofi.13268
[3] Kelly, B., & Xiu, D. (2023). Financial machine learning. Foundations and Trends in Finance, 13(3–4), 205–363.
[4] Romano, J. P., & Wolf, M. (2005). Stepwise multiple testing as formalized data snooping. Econometrica, 73(4), 1237–1282.
[5] Sezer, O. B., Gudelek, M. U., & Ozbayoglu, A. M. (2020). Financial time series forecasting with deep learning: A systematic literature review 2005–2019. Applied Soft Computing, 90, 106181.
"""
    findings = [f for f in _run_cite(md) if f.rule_id == "CITE-003"]
    # Zero CRITICAL missing refs; ONLY Jiang (#2) should be flagged as uncited!
    assert [f.severity for f in findings] == [Severity.WARNING]
    assert "Reference #2" in findings[0].message


def test_cite003_zh_paren_multi_citations_and_cite001_centered_snippet() -> None:
    md = """# Results

已有研究表明市场存在显著的异象特征（另见张三等，2023；李四，2024）。

""" + ("Long introductory context word " * 8) + """detailed robustness checks appear in Table 4 and follow later.

## 参考文献

[1] 张三, 王五. (2023). 市场异象研究. 金融研究.
[2] 李四. (2024). 量化策略实证. 经济研究.
"""
    findings = _run_cite(md)
    assert [f for f in findings if f.rule_id == "CITE-003"] == []
    c1 = [f for f in findings if f.rule_id == "CITE-001"]
    assert len(c1) == 1
    assert "Table 4" in c1[0].evidence["quoted_text"]


def test_citation_cache_thread_safety(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from reviewer0.engines.citations import _CitationCache

    cache = _CitationCache(tmp_path / "citations.sqlite")

    def worker(i: int) -> dict | None:
        key = f"crossref:10.1000/test.{i}"
        cache.set(key, {"status": "found", "title": f"Paper {i}"})
        return cache.get(key)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(worker, range(12)))
    assert all(r is not None and r["status"] == "found" for r in results)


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


def test_cite001_range_refs_tables_and_figures() -> None:
    md = """# Results

As illustrated in Figures 1–3 and Tables 1-2, performance is stable.

Table 1: First table.
| A | B |
| --- | --- |
| 1 | 2 |

Table 2: Second table.
| A | B |
| --- | --- |
| 3 | 4 |

Figure 1: Plot A.

Figure 2: Plot B.

Figure 3: Plot C.
"""
    findings = [f for f in _run_cite(md) if f.rule_id in {"CITE-001", "CITE-002"}]
    assert findings == []


def test_cite003_unicode_compound_surnames_year_suffix_and_cite006_no_collision() -> None:
    md = """# Literature

We use block bootstrap (Künsch, 1989) and meta-labeling (López de Prado, 2018).
See also Bell et al. (2026a, b), Sarkar (2024), Sarkar and Vafa (2024), and Kakhbod and Li (2025a, 2025b).

## References

Bell et al. (2026a) Sebastian Bell, Ali Kakhbod, Martin Lettau, and Abdolreza Nazemi. Glass box machine learning and corporate bond returns. Working Paper, 2026a.
Bell et al. (2026b) Sebastian Bell, Ali Kakhbod, Martin Lettau, and Abdolreza Nazemi. AlphaGlass: Interpretable characteristic-based portfolios. Working Paper, 2026b.
Kakhbod and Li (2025a) Ali Kakhbod and Peiyao Li. NoLBERT: A no lookahead language model. arXiv preprint, 2025a.
Kakhbod and Li (2025b) Ali Kakhbod and Peiyao Li. NoLBERT for empirical research. SSRN Working Paper, 2025b.
Künsch (1989) Hans R. Künsch. The jackknife and the bootstrap for general stationary observations. Annals of Statistics, 17(3):1217–1241, 1989.
López de Prado (2018) Marcos López de Prado. Advances in Financial Machine Learning. Wiley, 2018.
Sarkar (2024) Suproteem Sarkar. StoriesLM: A family of language models with time-indexed training data. SSRN Working Paper, 2024.
Sarkar and Vafa (2024) Suproteem Sarkar and Keyon Vafa. Lookahead bias in pretrained language models. SSRN Working Paper, 2024.
"""
    findings = _run_cite(md)
    assert [f for f in findings if f.rule_id == "CITE-003"] == []
    assert [f for f in findings if f.rule_id == "CITE-006"] == []
