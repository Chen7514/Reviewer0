"""Deterministic generator of 60 bilingual (EN/ZH) synthetic manuscripts + ground truth.

Generates 45 planted-fault manuscripts covering all 4 engines (MATH, RECON, CITE, STYLE)
plus 15 tricky clean negative-control manuscripts across Markdown, DOCX, and CSV pairs.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor


@dataclass(slots=True)
class BenchmarkCase:
    case_id: str
    category: str
    language: str
    doc_type: str
    profile: str
    is_clean_control: bool
    doc_relpath: str
    data_relpaths: list[str] = field(default_factory=list)
    expected_rules: dict[str, int] = field(default_factory=dict)
    description: str = ""


def _write_md(root: Path, rel: str, content: str) -> str:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return rel


def _write_csv(root: Path, rel: str, content: str) -> str:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return rel


def _make_clean_docx(
    path: Path,
    *,
    title: str,
    paragraphs: list[str],
    table_caption: str | None = None,
    table_headers: list[str] | None = None,
    table_rows: list[list[str]] | None = None,
    table_note: str | None = None,
    shade_header: bool = False,
    add_vertical_border: bool = False,
    add_draft_red: bool = False,
    add_highlight: bool = False,
    add_tracked_ins: bool = False,
    heading_color: RGBColor | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    h = doc.add_heading(title, level=1)
    if heading_color and h.runs:
        h.runs[0].font.color.rgb = heading_color

    for text in paragraphs:
        doc.add_paragraph(text)

    if add_draft_red:
        p = doc.add_paragraph("Final check note: ")
        r = p.add_run("remember to double-check this paragraph before emailing advisor.")
        r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)

    if add_highlight:
        p = doc.add_paragraph("Margin check: ")
        r = p.add_run("highlighted draft text")
        r.font.highlight_color = WD_COLOR_INDEX.YELLOW

    if add_tracked_ins:
        p = doc.add_paragraph("Revised result ")
        ins = OxmlElement("w:ins")
        r = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.text = "inserted via track changes"
        r.append(t)
        ins.append(r)
        p._p.append(ins)

    if table_caption:
        doc.add_paragraph(table_caption)
    if table_headers and table_rows is not None:
        tbl = doc.add_table(rows=1 + len(table_rows), cols=len(table_headers))
        for c_idx, hdr in enumerate(table_headers):
            tbl.rows[0].cells[c_idx].text = hdr
        for r_idx, r_vals in enumerate(table_rows, 1):
            for c_idx, val in enumerate(r_vals):
                tbl.rows[r_idx].cells[c_idx].text = val

        if shade_header:
            for cell in tbl.rows[0].cells:
                tc_pr = cell._tc.get_or_add_tcPr()
                shd = OxmlElement("w:shd")
                shd.set(qn("w:fill"), "D9E2F3")
                tc_pr.append(shd)
        if add_vertical_border:
            tc_pr = tbl.rows[0].cells[0]._tc.get_or_add_tcPr()
            tc_b = OxmlElement("w:tcBorders")
            left = OxmlElement("w:left")
            left.set(qn("w:val"), "single")
            tc_b.append(left)
            tc_pr.append(tc_b)

    if table_note:
        doc.add_paragraph(table_note)

    doc.save(str(path))


def generate_benchmark_suite(output_dir: str | Path, *, seed: int = 42) -> list[BenchmarkCase]:
    """Generate 60 deterministic EN/ZH synthetic manuscripts and save manifest.json."""
    rng = random.Random(seed)
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    cases: list[BenchmarkCase] = []

    # =========================================================================
    # GROUP A: 12 Table Math & Stats Fault Cases (MATH-001 .. MATH-007)
    # =========================================================================
    # A1-A2: MATH-001 row total & column total (EN + ZH)
    for idx, lang in enumerate(("en", "zh"), 1):
        a, b = rng.randint(20, 80), rng.randint(30, 90)
        wrong_total = a + b + rng.randint(5, 15)
        if lang == "en":
            md = (
                f"# 1. Financial Summary\n\nSee Table 1.\n\nTable 1. Regional Revenue\n"
                f"| Region | Revenue |\n| --- | --- |\n| North | {a} |\n| South | {b} |\n| Total | {wrong_total} |\n"
            )
        else:
            md = (
                f"# 1. 区域营收汇总\n\n详见表 1。\n\n表 1 区域营收\n"
                f"| 区域 | 营收 |\n| --- | --- |\n| 华东 | {a} |\n| 华南 | {b} |\n| 合计 | {wrong_total} |\n"
            )
        rel = _write_md(root, f"docs/math001_{idx}_{lang}.md", md)
        cases.append(
            BenchmarkCase(
                case_id=f"MATH001_{idx}_{lang.upper()}",
                category="math",
                language=lang,
                doc_type="markdown",
                profile="business",
                is_clean_control=False,
                doc_relpath=rel,
                expected_rules={"MATH-001": 1},
                description="Wrong Total row sum",
            )
        )

    # A3-A4: MATH-002 share sum != 100% (EN + ZH)
    for idx, lang in enumerate(("en", "zh"), 1):
        if lang == "en":
            md = (
                "# 1. Asset Allocation\n\nSee Table 1.\n\nTable 1. Portfolio Weights\n"
                "| Asset | Share (%) |\n| --- | --- |\n| Equity | 52.0% |\n| Bond | 35.0% |\n| Cash | 19.0% |\n"
            )
        else:
            md = (
                "# 1. 组合配置\n\n详见表 1。\n\n表 1 资产配置占比\n"
                "| 资产 | 占比 (%) |\n| --- | --- |\n| 股票 | 48.0% |\n| 债券 | 36.0% |\n| 现金 | 11.0% |\n"
            )
        rel = _write_md(root, f"docs/math002_{idx}_{lang}.md", md)
        cases.append(
            BenchmarkCase(
                case_id=f"MATH002_{idx}_{lang.upper()}",
                category="math",
                language=lang,
                doc_type="markdown",
                profile="business",
                is_clean_control=False,
                doc_relpath=rel,
                expected_rules={"MATH-002": 1},
                description="Share column does not sum to 100%",
            )
        )

    # A5-A6: MATH-003 p-value vs stars (EN + ZH)
    md_m3_en = (
        "# 1. Hypothesis Tests\n\nResults in Table 1.\n\nTable 1. Model Significance\n"
        "| Variable | Coef | p-value |\n| --- | --- | --- |\n| X1 | 0.42** | 0.085 |\n| X2 | 0.77* | 0.062 |\n\n"
        "Note: * p < 0.10, ** p < 0.05, *** p < 0.01.\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="MATH003_1_EN",
            category="math",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/math003_1_en.md", md_m3_en),
            expected_rules={"MATH-003": 1},
            description="p=0.085 wrongly marked with **",
        )
    )
    md_m3_zh = (
        "# 1. 显著性检验\n\n见表 1。\n\n表 1 检验结果\n"
        "| 变量 | 系数 | p值 |\n| --- | --- | --- |\n| 因子A | 0.31*** | 0.041 |\n\n"
        "注：* p < 0.10, ** p < 0.05, *** p < 0.01。\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="MATH003_2_ZH",
            category="math",
            language="zh",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/math003_2_zh.md", md_m3_zh),
            expected_rules={"MATH-003": 1},
            description="p=0.041 wrongly marked with ***",
        )
    )

    # A7-A8: MATH-004 derived YoY / pp change (EN + ZH)
    md_m4_en = (
        "# 1. Performance\n\nSee Table 1.\n\nTable 1. Annual Growth\n"
        "| Metric | 2024 | 2025 | YoY Growth (%) |\n| --- | --- | --- |\n| Revenue | 200 | 250 | 18.0% |\n| Cost | 100 | 110 | 10.0% |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="MATH004_1_EN",
            category="math",
            language="en",
            doc_type="markdown",
            profile="business",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/math004_1_en.md", md_m4_en),
            expected_rules={"MATH-004": 1},
            description="YoY growth 200->250 reported as 18.0% instead of 25.0%",
        )
    )
    md_m4_zh = (
        "# 1. 经营表现\n\n如表 1 所示。\n\n表 1 利润率变动\n"
        "| 指标 | 2024 | 2025 | 变动 (百分点) |\n| --- | --- | --- |\n| 毛利率 | 30.0% | 34.5% | +2.5 百分点 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="MATH004_2_ZH",
            category="math",
            language="zh",
            doc_type="markdown",
            profile="business",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/math004_2_zh.md", md_m4_zh),
            expected_rules={"MATH-004": 1},
            description="pp margin change 30.0%->34.5% reported as +2.5 pp",
        )
    )

    # A9-A10: MATH-005 impossible bounds (negative SD + Adj R² > R²)
    md_m5_1 = (
        "# 1. Summary Stats\n\nSee Table 1.\n\nTable 1. Descriptive Statistics\n"
        "| Variable | Min | Mean | Max | SD |\n| --- | --- | --- | --- | --- |\n| Return | -0.10 | 0.02 | 0.15 | -0.04 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="MATH005_1_EN",
            category="math",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/math005_1_en.md", md_m5_1),
            expected_rules={"MATH-005": 1},
            description="Negative standard deviation",
        )
    )
    md_m5_2 = (
        "# 1. 回归拟合度\n\n见表 1。\n\n表 1 回归统计\n"
        "| 指标 | 模型1 |\n| --- | --- |\n| R² | 0.312 |\n| 调整后R² | 0.345 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="MATH005_2_ZH",
            category="math",
            language="zh",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/math005_2_zh.md", md_m5_2),
            expected_rules={"MATH-005": 1},
            description="Adjusted R² > R²",
        )
    )

    # A11: MATH-006 inconsistent decimal precision
    md_m6 = (
        "# 1. Model Table\n\nSee Table 1.\n\nTable 1. Error Comparison\n"
        "| Model | RMSE |\n| --- | --- |\n| OLS | 0.12 |\n| RF | 0.1145 |\n| MLP | 1 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="MATH006_1_EN",
            category="math",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/math006_1_en.md", md_m6),
            expected_rules={"MATH-006": 1},
            description="Mixed decimal precision in RMSE column",
        )
    )

    # A12: MATH-007 regression coef / SE vs stacked stars
    md_m7 = (
        "# 1. Empirical Regression\n\nSee Table 1.\n\nTable 1. Baseline OLS\n"
        "| Variable | (1) |\n| --- | --- |\n| Treatment | 0.120*** |\n| | (0.250) |\n\n"
        "Note: Standard errors in parentheses. * p < 0.1, ** p < 0.05, *** p < 0.01.\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="MATH007_1_EN",
            category="math",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/math007_1_en.md", md_m7),
            expected_rules={"MATH-007": 1},
            description="Stacked coef/SE yields |t|=0.48 but marked ***",
        )
    )

    # =========================================================================
    # GROUP B: 15 Three-Way Reconciliation Fault Cases (RECON-001 .. RECON-007)
    # =========================================================================
    # B1-B3: RECON-001 prose vs table (EN, ZH, DOCX)
    md_r1_en = (
        "# 1. Results\n\nAs shown in Table 1, Revenue growth reached 18.4%.\n\nTable 1. Summary\n"
        "| Metric | Growth |\n| --- | --- |\n| Revenue | 14.8% |\n| Profit | 9.2% |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON001_1_EN",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="business",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon001_1_en.md", md_r1_en),
            expected_rules={"RECON-001": 1},
            description="Transposed digits 18.4% vs 14.8%",
        )
    )
    md_r1_zh = (
        "# 1. 实证结果\n\n如表 1 所示，沪深300的RMSE为 0.165。\n\n表 1 模型误差\n"
        "| 指数 | RMSE |\n| --- | --- |\n| 沪深300 | 0.156 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON001_2_ZH",
            category="reconcile",
            language="zh",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon001_2_zh.md", md_r1_zh),
            expected_rules={"RECON-001": 1},
            description="Chinese prose vs table mismatch with index name 沪深300",
        )
    )
    docx_r1_rel = "docs/recon001_3_docx.docx"
    _make_clean_docx(
        root / docx_r1_rel,
        title="1. Forecast Results",
        paragraphs=["As shown in Table 1, LSTM MAE is 0.088."],
        table_caption="Table 1. Model Errors",
        table_headers=["Model", "MAE"],
        table_rows=[["OLS", "0.105"], ["LSTM", "0.072"]],
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON001_3_DOCX",
            category="reconcile",
            language="en",
            doc_type="docx",
            profile="academic",
            is_clean_control=False,
            doc_relpath=docx_r1_rel,
            expected_rules={"RECON-001": 1},
            description="DOCX prose vs table mismatch",
        )
    )

    # B4-B5: RECON-002 direction reversal (EN + ZH)
    md_r2_en = (
        "# 1. Margins\n\nAs shown in Table 1, Operating Profit rose by 4.6%.\n\nTable 1. Profit Changes\n"
        "| Metric | YoY Change |\n| --- | --- |\n| Operating Profit | -4.6% |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON002_1_EN",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="business",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon002_1_en.md", md_r2_en),
            expected_rules={"RECON-002": 1},
            description="Prose says rose by 4.6% while table shows -4.6%",
        )
    )
    md_r2_zh = (
        "# 1. 利润变动\n\n如表 1 所示，净利润下降了 6.3%。\n\n表 1 财务变动\n"
        "| 指标 | 同比变动 |\n| --- | --- |\n| 净利润 | +6.3% |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON002_2_ZH",
            category="reconcile",
            language="zh",
            doc_type="markdown",
            profile="business",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon002_2_zh.md", md_r2_zh),
            expected_rules={"RECON-002": 1},
            description="Chinese downward verb vs positive +6.3% table cell",
        )
    )

    # B6-B7: RECON-003 100x percent scale slip (prose & CSV)
    md_r3_1 = (
        "# 1. Accuracy\n\nAs shown in Table 1, RF Accuracy reached 0.845%.\n\nTable 1. Model Accuracy\n"
        "| Model | Accuracy |\n| --- | --- |\n| RF | 84.5% |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON003_1_EN",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon003_1_en.md", md_r3_1),
            expected_rules={"RECON-003": 1},
            description="Prose 0.845% vs table 84.5%",
        )
    )
    csv_r3 = _write_csv(root, "data/recon003_2.csv", "Model,Accuracy\nRF,0.845\nMLP,0.790\n")
    md_r3_2 = (
        "# 1. Accuracy\n\nSee Table 1.\n\nTable 1. Model Accuracy\n"
        "| Model | Accuracy |\n| --- | --- |\n| RF | 84.5% |\n| MLP | 0.79% |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON003_2_CSV",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon003_2_csv.md", md_r3_2),
            data_relpaths=[csv_r3],
            expected_rules={"RECON-003": 1},
            description="Table 0.79% vs CSV 0.790 (79.0%)",
        )
    )

    # B8-B9: RECON-004 sample size N conflict (prose-internal & raw CSV)
    md_r4_1 = (
        "# 1. Sample\n\nThe full dataset has N = 701 trading days.\n\n"
        "In Section 3, we run regressions on all N = 688 observations.\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON004_1_EN",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon004_1_en.md", md_r4_1),
            expected_rules={"RECON-004": 1},
            description="Internal N=701 vs N=688 conflict",
        )
    )
    raw_rows = ["date,ret"] + [f"2025-02-{i:02d},0.01" for i in range(1, 29)]
    csv_r4 = _write_csv(root, "data/recon004_2.csv", "\n".join(raw_rows) + "\n")
    md_r4_2 = "# 1. 数据说明\n\n本文样本共有 35 个交易日。\n"
    cases.append(
        BenchmarkCase(
            case_id="RECON004_2_ZH_CSV",
            category="reconcile",
            language="zh",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon004_2_zh.md", md_r4_2),
            data_relpaths=[csv_r4],
            expected_rules={"RECON-004": 1},
            description="Chinese sample size 35 vs CSV 28 rows",
        )
    )

    # B10-B11: RECON-005 direct CSV diff & descriptive stats recomputation
    csv_r5_1 = _write_csv(root, "data/recon005_1.csv", "Model,RMSE,MAE\nOLS,0.140,0.105\nRF,0.118,0.089\n")
    md_r5_1 = (
        "# 1. Results\n\nSee Table 1.\n\nTable 1. Metrics\n"
        "| Model | RMSE | MAE |\n| --- | --- | --- |\n| OLS | 0.140 | 0.105 |\n| RF | 0.155 | 0.089 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON005_1_CSV",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon005_1.md", md_r5_1),
            data_relpaths=[csv_r5_1],
            expected_rules={"RECON-005": 1},
            description="Direct table vs CSV cell mismatch",
        )
    )
    csv_r5_2 = _write_csv(root, "data/recon005_2.csv", "ret\n10\n20\n30\n40\n")
    md_r5_2 = (
        "# 1. Summary\n\nSee Table 1.\n\nTable 1. Descriptive Statistics\n"
        "| Variable | N | Mean | Min | Max |\n| --- | --- | --- | --- | --- |\n| ret | 4 | 27.50 | 10.00 | 40.00 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON005_2_STATS",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon005_2.md", md_r5_2),
            data_relpaths=[csv_r5_2],
            expected_rules={"RECON-005": 1},
            description="Descriptive stats Mean recomputation mismatch",
        )
    )

    # B12-B13: RECON-006 off-by-one rounding slip (prose & CSV)
    md_r6_1 = (
        "# 1. Rates\n\nAs shown in Table 1, Beta rate is 12.3%.\n\nTable 1. Rates\n"
        "| Asset | Rate |\n| --- | --- |\n| Beta | 12.37% |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON006_1_PROSE",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="business",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon006_1.md", md_r6_1),
            expected_rules={"RECON-006": 1},
            description="12.37% wrongly truncated to 12.3%",
        )
    )
    csv_r6_2 = _write_csv(root, "data/recon006_2.csv", "Model,RMSE\nOLS,0.1234\nRF,0.1288\n")
    md_r6_2 = (
        "# 1. Errors\n\nSee Table 1.\n\nTable 1. Rounded Errors\n"
        "| Model | RMSE |\n| --- | --- |\n| OLS | 0.123 |\n| RF | 0.128 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON006_2_CSV",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon006_2.md", md_r6_2),
            data_relpaths=[csv_r6_2],
            expected_rules={"RECON-006": 1},
            description="CSV 0.1288 wrongly truncated to 0.128",
        )
    )

    # B14-B15: RECON-007 unit / magnitude slip (万元->亿元 & bps->%)
    md_r7_zh = (
        "# 1. 营收\n\n如表 1 所示，华东区营收达到 15.8亿元。\n\n表 1 区域营收（单位：万元）\n"
        "| 区域 | 营收 (万元) |\n| --- | --- |\n| 华东区 | 15.8 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON007_1_ZH",
            category="reconcile",
            language="zh",
            doc_type="markdown",
            profile="business",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon007_1_zh.md", md_r7_zh),
            expected_rules={"RECON-007": 1},
            description="15.8 万元 written as 15.8 亿元",
        )
    )
    md_r7_en = (
        "# 1. Spread\n\nAs shown in Table 1, CorpA spread widened to 2.5%.\n\nTable 1. Credit Spread\n"
        "| Bond | Spread (bps) |\n| --- | --- |\n| CorpA | 2.5 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="RECON007_2_EN",
            category="reconcile",
            language="en",
            doc_type="markdown",
            profile="business",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/recon007_2_en.md", md_r7_en),
            expected_rules={"RECON-007": 1},
            description="2.5 bps written as 2.5%",
        )
    )

    # =========================================================================
    # GROUP C: 9 Cross-Reference & Citation Fault Cases (CITE-001..003, 005, 006)
    # =========================================================================
    md_c1_en = "# 1. Results\n\nAs shown in Table 1 and Table 3, gains hold.\n\nTable 1. Main\n| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    cases.append(
        BenchmarkCase(
            case_id="CITE001_1_EN",
            category="citations",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/cite001_1_en.md", md_c1_en),
            expected_rules={"CITE-001": 1},
            description="Dangling Table 3 reference",
        )
    )
    md_c1_zh = "# 1. 结论\n\n如图 2 所示，策略收益稳定。\n\n图 1 收益曲线\n"
    cases.append(
        BenchmarkCase(
            case_id="CITE001_2_ZH",
            category="citations",
            language="zh",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/cite001_2_zh.md", md_c1_zh),
            expected_rules={"CITE-001": 1, "CITE-002": 1},
            description="Dangling 图 2 + orphan 图 1",
        )
    )
    md_c2_gap = (
        "# 1. Results\n\nSee Table 1 and Table 3.\n\n"
        "Table 1. First\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
        "Table 3. Third\n| A | B |\n| --- | --- |\n| 3 | 4 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="CITE002_1_GAP",
            category="citations",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/cite002_1.md", md_c2_gap),
            expected_rules={"CITE-002": 1},
            description="Table numbering skips 2",
        )
    )
    md_c2_dup = (
        "# 1. Results\n\nSee Table 1.\n\n"
        "Table 1. First\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
        "Table 1. Duplicate\n| A | B |\n| --- | --- |\n| 3 | 4 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="CITE002_2_DUP",
            category="citations",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/cite002_2.md", md_c2_dup),
            expected_rules={"CITE-002": 1},
            description="Duplicate Table 1 caption",
        )
    )
    md_c3_num = (
        "# 1. Intro\n\nPrior studies [1, 3] confirm this.\n\n## References\n\n"
        "[1] Smith, J. (2024). Deterministic Auditing Methods in Empirical Finance.\n"
        "[2] Lee, K. (2023). Uncited Background Paper in Corporate Governance.\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="CITE003_1_NUM",
            category="citations",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/cite003_1.md", md_c3_num),
            expected_rules={"CITE-003": 2},
            description="Missing [3] + uncited [2]",
        )
    )
    md_c3_ay = (
        "# 1. 文献综述\n\n张三等（2023）与王五（2025）讨论了波动率建模。\n\n## 参考文献\n\n"
        "[1] 张三, 李四. (2023). 中国资本市场波动率实证研究. 金融研究.\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="CITE003_2_ZH_AY",
            category="citations",
            language="zh",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/cite003_2_zh.md", md_c3_ay),
            expected_rules={"CITE-003": 1},
            description="Chinese author-year 王五（2025） missing from bibliography",
        )
    )
    md_c5_year = (
        "# 1. Intro\n\nSee [1].\n\n## References\n\n"
        "[1] Smith, J. Deterministic Auditing Without Publication Year Listed Here.\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="CITE005_1_NOYEAR",
            category="citations",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/cite005_1.md", md_c5_year),
            expected_rules={"CITE-005": 1},
            description="Bibliography entry missing publication year",
        )
    )
    md_c6_doi = (
        "# 1. Intro\n\nSee [1, 2].\n\n## References\n\n"
        "[1] Smith, J. (2024). Asset Pricing with Machine Learning. DOI: 10.1000/dup.1\n"
        "[2] Smith, J. (2024). Asset Pricing with Machine Learning. DOI: 10.1000/dup.1\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="CITE006_1_DOI",
            category="citations",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/cite006_1.md", md_c6_doi),
            expected_rules={"CITE-006": 1},
            description="Duplicate bibliography entry by DOI",
        )
    )
    md_c6_title = (
        "# 1. Intro\n\nSee [1, 2].\n\n## References\n\n"
        "[1] Alpha, A. (2023). Cross-Sectional Volatility Forecasting Models. Journal of Finance.\n"
        "[2] Alpha, A. (2023). Cross-Sectional Volatility Forecasting Models. Working Paper.\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="CITE006_2_TITLE",
            category="citations",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/cite006_2.md", md_c6_title),
            expected_rules={"CITE-006": 1},
            description="Duplicate bibliography entry by normalized (title, year)",
        )
    )

    # =========================================================================
    # GROUP D: 9 Formatting & Hygiene Fault Cases (STYLE-001 .. STYLE-005)
    # =========================================================================
    docx_s1_1 = "docs/style001_1.docx"
    _make_clean_docx(
        root / docx_s1_1,
        title="1. Draft Manuscript",
        paragraphs=["This section summarizes baseline results."],
        add_draft_red=True,
        add_highlight=True,
    )
    cases.append(
        BenchmarkCase(
            case_id="STYLE001_1_COLOR_HL",
            category="hygiene",
            language="en",
            doc_type="docx",
            profile="general",
            is_clean_control=False,
            doc_relpath=docx_s1_1,
            expected_rules={"STYLE-001": 2},
            description="DOCX residual red draft text + yellow highlight",
        )
    )
    docx_s1_2 = "docs/style001_2.docx"
    _make_clean_docx(
        root / docx_s1_2,
        title="1. Track Changes Draft",
        paragraphs=["Clean intro paragraph."],
        add_tracked_ins=True,
    )
    cases.append(
        BenchmarkCase(
            case_id="STYLE001_2_TRACKED",
            category="hygiene",
            language="en",
            doc_type="docx",
            profile="general",
            is_clean_control=False,
            doc_relpath=docx_s1_2,
            expected_rules={"STYLE-001": 1},
            description="DOCX unaccepted <w:ins> tracked change",
        )
    )
    docx_s2 = "docs/style002_1.docx"
    _make_clean_docx(
        root / docx_s2,
        title="1. Empirical Results",
        paragraphs=["See Table 1 below."],
        table_caption="Table 1. Regression Summary",
        table_headers=["Model", "RMSE"],
        table_rows=[["OLS", "0.145"], ["RF", "0.120"]],
        shade_header=True,
        add_vertical_border=True,
    )
    cases.append(
        BenchmarkCase(
            case_id="STYLE002_1_THREELINE",
            category="hygiene",
            language="en",
            doc_type="docx",
            profile="academic",
            is_clean_control=False,
            doc_relpath=docx_s2,
            expected_rules={"STYLE-002": 1},
            description="Academic DOCX table with vertical borders and blue shading",
        )
    )
    md_s3_en = "# 1. Draft\n\nFinal benchmark numbers are TBD.\n\nError! Reference source not found.\n"
    cases.append(
        BenchmarkCase(
            case_id="STYLE003_1_EN",
            category="hygiene",
            language="en",
            doc_type="markdown",
            profile="general",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/style003_1_en.md", md_s3_en),
            expected_rules={"STYLE-003": 2},
            description="TBD placeholder + broken Word field",
        )
    )
    md_s3_zh = "# 1. 结论\n\n此处样本稳健性分析待补充。\n"
    cases.append(
        BenchmarkCase(
            case_id="STYLE003_2_ZH",
            category="hygiene",
            language="zh",
            doc_type="markdown",
            profile="general",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/style003_2_zh.md", md_s3_zh),
            expected_rules={"STYLE-003": 1},
            description="Chinese 待补充 placeholder",
        )
    )
    md_s4_skip = "# 1. Intro\n\n### 1.1 Skipped H2\n\nBody text.\n"
    cases.append(
        BenchmarkCase(
            case_id="STYLE004_1_SKIP",
            category="hygiene",
            language="en",
            doc_type="markdown",
            profile="general",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/style004_1.md", md_s4_skip),
            expected_rules={"STYLE-004": 1},
            description="Heading hierarchy skips H2",
        )
    )
    md_s4_dup = "# 1. Overview\n\n## 2.1 Method\n\nText.\n\n## 2.1 Duplicate Method\n\nMore text.\n"
    cases.append(
        BenchmarkCase(
            case_id="STYLE004_2_DUP",
            category="hygiene",
            language="en",
            doc_type="markdown",
            profile="general",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/style004_2.md", md_s4_dup),
            expected_rules={"STYLE-004": 1},
            description="Duplicate section number 2.1",
        )
    )
    md_s5_bracket = "# 1. Notes\n\nThis paragraph has an unclosed bracket (check carefully.\n"
    cases.append(
        BenchmarkCase(
            case_id="STYLE005_1_BRACKET",
            category="hygiene",
            language="en",
            doc_type="markdown",
            profile="general",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/style005_1.md", md_s5_bracket),
            expected_rules={"STYLE-005": 1},
            description="Unclosed parenthesis",
        )
    )
    md_s5_zh_punct = "# 1. 摘要\n\n本文研究了股票波动率预测,取得了较好的样本外表现。\n"
    cases.append(
        BenchmarkCase(
            case_id="STYLE005_2_ZH_PUNCT",
            category="hygiene",
            language="zh",
            doc_type="markdown",
            profile="general",
            is_clean_control=False,
            doc_relpath=_write_md(root, "docs/style005_2.md", md_s5_zh_punct),
            expected_rules={"STYLE-005": 1},
            description="Stray ASCII comma inside Chinese sentence",
        )
    )

    # =========================================================================
    # GROUP E: 15 Clean Negative Controls (0 Expected Faults — FPR Stress Test)
    # =========================================================================
    clean_specs: list[tuple[str, str, str, str, list[str], str]] = [
        (
            "CLEAN_01_EN_MULTIPANEL",
            "en",
            "academic",
            (
                "# 1. Empirical Analysis\n\nAs shown in Table 1, Panel A total is 20.9 and Panel B total is 50.0.\n\n"
                "Table 1. Multi-Panel Revenue\n"
                "| Item | Revenue | Mean |\n| --- | --- | --- |\n| Panel A | | |\n| A1 | 10.4 | 5.2 |\n| A2 | 10.4 | 6.1 |\n"
                "| Total | 20.9 | 5.6 |\n| Panel B | | |\n| B1 | 30.0 | 8.0 |\n| B2 | 20.0 | 4.0 |\n| Total | 50.0 | 6.0 |\n"
            ),
            [],
            "Multi-panel totals with rounding drift and Mean column",
        ),
        (
            "CLEAN_02_EN_MULTISELECT",
            "en",
            "business",
            (
                "# 1. Survey Results\n\nSee Table 1 for respondent preferences.\n\nTable 1. Tool Usage\n"
                "| Tool | Share (%) | Cumulative (%) |\n| --- | --- | --- |\n| Python | 72% | 72% |\n| SQL | 58% | 130% |\n\n"
                "Note: Multiple choice survey; respondents may select all that apply.\n"
            ),
            [],
            "Multi-select survey exempt from MATH-002",
        ),
        (
            "CLEAN_03_EN_TSTAT_PARENS",
            "en",
            "academic",
            (
                "# 1. Regression\n\nSee Table 1.\n\nTable 1. OLS Results\n"
                "| Variable | (1) |\n| --- | --- |\n| Alpha | 0.150*** |\n| | (3.45) |\n\n"
                "Note: t-statistics in parentheses. * p < 0.1, ** p < 0.05, *** p < 0.01.\n"
            ),
            [],
            "Parenthesized t-statistics exempt from MATH-007 SE check",
        ),
        (
            "CLEAN_04_EN_NEGATED_VERB",
            "en",
            "business",
            (
                "# 1. Margins\n\nAs shown in Table 1, Operating Profit did not increase by 5.2% and actually fell by 5.2%.\n\n"
                "Table 1. Changes\n| Metric | YoY Change |\n| --- | --- |\n| Operating Profit | -5.2% |\n"
            ),
            [],
            "Negated upward verb + matching downward verb",
        ),
        (
            "CLEAN_05_EN_VALID_ROUNDING",
            "en",
            "business",
            (
                "# 1. Summary\n\nIn 2024, as shown in Table 1, Alpha reached 12.3% and Beta reached 12.4%.\n\n"
                "Table 1. Precise Rates\n| Asset | Rate |\n| --- | --- |\n| Alpha | 12.34% |\n| Beta | 12.36% |\n"
            ),
            [],
            "Valid coarser rounding (12.34->12.3, 12.36->12.4) + year noise",
        ),
        (
            "CLEAN_06_EN_TRAINTEST_N",
            "en",
            "academic",
            (
                "# 1. Dataset\n\nOur full sample consists of 701 observations (N = 701).\n\n"
                "We split the data into a training set (N = 560) and a test set (N = 141).\n"
            ),
            [],
            "Train/test split sample sizes do not contradict total N",
        ),
        (
            "CLEAN_07_ZH_UNIT_CONVERSION",
            "zh",
            "business",
            (
                "# 1. 区域业绩\n\n如表 1 所示，华南区营收折合 1.25亿元，表现稳健。\n\n表 1 区域营收（单位：万元）\n"
                "| 区域 | 营收 (万元) |\n| --- | --- |\n| 华南区 | 12500 |\n"
            ),
            [],
            "Valid Chinese unit conversion 12500万元 -> 1.25亿元",
        ),
        (
            "CLEAN_08_ZH_INDEX_AND_CITE",
            "zh",
            "academic",
            (
                "# 1. 实证设计\n\n基于张三等（2023）的方法，如表 1 与表 A1 所示，沪深300的RMSE为 0.124。\n\n"
                "表 1 主样本误差\n| 指数 | RMSE |\n| --- | --- |\n| 沪深300 | 0.124 |\n\n"
                "表 A1 附录稳健性\n| 指数 | RMSE |\n| --- | --- |\n| 中证500 | 0.131 |\n\n"
                "## 参考文献\n\n[1] 张三, 李四. (2023). 沪深300指数波动率预测研究. 金融研究.\n"
            ),
            [],
            "Chinese index names + Appendix table + matched ZH author-year citation",
        ),
        (
            "CLEAN_09_EN_CODE_AND_LIST",
            "en",
            "general",
            (
                "# 1. Implementation\n\n1) Array indexing like arr[1] and x[2] is not a citation.\n\n"
                "```python\n# TODO: TBD inside code block is completely fine\nval = arr[99]\n```\n"
            ),
            [],
            "Code block TBD + array indexing + 1) list marker",
        ),
        (
            "CLEAN_10_EN_PP_AND_YOY",
            "en",
            "business",
            (
                "# 1. Margins\n\nSee Table 1.\n\nTable 1. Margin Expansion\n"
                "| Metric | 2024 | 2025 | Change (pp) |\n| --- | --- | --- | --- |\n| Gross Margin | 32.5% | 35.0% | +2.5 pp |\n"
            ),
            [],
            "Clean percentage-point margin change",
        ),
        (
            "CLEAN_11_EN_REFS_RANGE",
            "en",
            "academic",
            (
                "# 1. Literature\n\nPrior studies [1-3] confirm the factor premium (see Table 1 and Fig. 1).\n\n"
                "Table 1. Factors\n| Factor | Mean | SD |\n| --- | --- | --- |\n| MKT | 0.05 | 0.15 |\n\n"
                "Figure 1. Cumulative Factor Return\n\n## References\n\n"
                "[1] Alpha, A. (2022). Factor Models in Equity Markets. Journal of Finance.\n"
                "[2] Beta, B. (2023). Risk Premia Across Regions. Review of Financial Studies.\n"
                "[3] Gamma, C. (2024). Empirical Asset Pricing Methods. Journal of Financial Economics.\n"
            ),
            [],
            "Clean numeric range [1-3] + matched Table 1 & Fig. 1",
        ),
        (
            "CLEAN_12_EN_STARS_LEGEND",
            "en",
            "academic",
            (
                "# 1. Tests\n\nSee Table 1.\n\nTable 1. Hypothesis Tests\n"
                "| Variable | Coef | SE | t-stat | p-value |\n| --- | --- | --- | --- | --- |\n"
                "| X1 | 0.400** | 0.180 | 2.22 | 0.028 |\n| X2 | 0.900*** | 0.250 | 3.60 | 0.001 |\n\n"
                "Note: * p < 0.10, ** p < 0.05, *** p < 0.01.\n"
            ),
            [],
            "Clean coef/SE/t-stat/p-value/stars table",
        ),
    ]

    for cid, lang, prof, md_text, data_rels, desc in clean_specs:
        rel = _write_md(root, f"docs/{cid.lower()}.md", md_text)
        cases.append(
            BenchmarkCase(
                case_id=cid,
                category="clean",
                language=lang,
                doc_type="markdown",
                profile=prof,
                is_clean_control=True,
                doc_relpath=rel,
                data_relpaths=data_rels,
                expected_rules={},
                description=desc,
            )
        )

    # CLEAN_13: Clean CSV decimal-to-percent reconciliation
    csv_c13 = _write_csv(root, "data/clean_13.csv", "Model,Accuracy,RMSE\nOLS,0.785,0.145\nRF,0.852,0.121\n")
    md_c13 = (
        "# 1. Results\n\nAs shown in Table 1, RF Accuracy is 85.2% and RMSE is 0.121.\n\n"
        "Table 1. Model Performance\n| Model | Accuracy | RMSE |\n| --- | --- | --- |\n"
        "| OLS | 78.5% | 0.145 |\n| RF | 85.2% | 0.121 |\n"
    )
    cases.append(
        BenchmarkCase(
            case_id="CLEAN_13_CSV_PCT",
            category="clean",
            language="en",
            doc_type="markdown",
            profile="academic",
            is_clean_control=True,
            doc_relpath=_write_md(root, "docs/clean_13.md", md_c13),
            data_relpaths=[csv_c13],
            expected_rules={},
            description="Clean CSV decimal-to-percent alignment + prose match",
        )
    )

    # CLEAN_14: Clean business DOCX with corporate shaded header (auto profile -> business -> NO STYLE-002!)
    docx_c14 = "docs/clean_14_biz.docx"
    _make_clean_docx(
        root / docx_c14,
        title="1. Q4 2025 Executive Summary",
        paragraphs=[
            "EBITDA and quarterly revenue guidance exceeded FY2025 targets. See Table 1 for details.",
        ],
        table_caption="Table 1. Quarterly Revenue",
        table_headers=["Segment", "Q3", "Q4", "Total"],
        table_rows=[["Cloud", "100", "120", "220"], ["Enterprise", "80", "90", "170"], ["Total", "180", "210", "390"]],
        shade_header=True,
        heading_color=RGBColor(0x1F, 0x38, 0x64),
    )
    cases.append(
        BenchmarkCase(
            case_id="CLEAN_14_BIZ_DOCX",
            category="clean",
            language="en",
            doc_type="docx",
            profile="auto",
            is_clean_control=True,
            doc_relpath=docx_c14,
            expected_rules={},
            description="Business DOCX with blue heading & shaded table header (exempt via auto business profile)",
        )
    )

    # CLEAN_15: Clean Chinese academic DOCX (pure three-line style, no vertical borders, no shading)
    docx_c15 = "docs/clean_15_zh_acad.docx"
    _make_clean_docx(
        root / docx_c15,
        title="1. 实证分析与稳健性检验",
        paragraphs=[
            "摘要：本文采用实证分析方法验证模型有效性。如表 1 所示，基准模型样本外误差为 0.118。",
        ],
        table_caption="表 1 样本外预测误差",
        table_headers=["模型", "RMSE"],
        table_rows=[["基准模型", "0.118"], ["对照模型", "0.132"]],
        table_note="注：数据来源 Wind，所有指标均保留三位小数。",
        shade_header=False,
        add_vertical_border=False,
    )
    cases.append(
        BenchmarkCase(
            case_id="CLEAN_15_ZH_DOCX",
            category="clean",
            language="zh",
            doc_type="docx",
            profile="academic",
            is_clean_control=True,
            doc_relpath=docx_c15,
            expected_rules={},
            description="Clean Chinese academic DOCX with zero draft artifacts",
        )
    )

    manifest_path = root / "manifest.json"
    manifest_path.write_text(
        json.dumps([asdict(c) for c in cases], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return cases


if __name__ == "__main__":
    default_dir = Path(__file__).resolve().parent / "corpus"
    generated = generate_benchmark_suite(default_dir)
    print(f"Generated {len(generated)} benchmark cases in {default_dir}")
