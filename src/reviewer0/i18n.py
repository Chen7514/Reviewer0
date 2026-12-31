"""Bilingual (EN / ZH) localization for Reviewer0 verdicts, severities, and findings."""

from __future__ import annotations

from typing import Literal

from reviewer0.models import AuditReport, Finding
from reviewer0.rules_catalog import RULES_BY_ID

VERDICT_ZH: dict[str, str] = {
    "REJECTED BY REVIEWER 0": "审稿人 0 号拒稿",
    "MAJOR REVISION": "建议大修",
    "MINOR REVISION": "建议小修",
    "READY FOR REVIEWER 2": "通过初审，可交审稿人 2 号",
}

SEVERITY_ZH: dict[str, str] = {
    "CRITICAL": "致命",
    "WARNING": "警告",
    "INFO": "提示",
}

PROFILE_ZH: dict[str, str] = {
    "auto": "自动识别",
    "academic": "学术论文",
    "business": "商业/金融研报",
    "general": "通用文档",
}


def resolve_output_lang(language_hint: str, requested_lang: str | None = None) -> Literal["en", "zh"]:
    """Resolve output display language from explicit override or document language hint."""
    if requested_lang == "zh":
        return "zh"
    if requested_lang == "en":
        return "en"
    return "zh" if language_hint == "zh" else "en"


def localize_finding(f: Finding, lang: str) -> tuple[str, str, str]:
    """Return localized (title, message, suggestion) for a finding (idempotent)."""
    if lang != "zh":
        return f.i18n_en if f.i18n_en is not None else (f.title, f.message, f.suggestion)
    if any("\u4e00" <= ch <= "\u9fff" for ch in f.title):
        return (f.title, f.message, f.suggestion)

    ev = f.evidence or {}
    t = f.title
    rid = f.rule_id
    p_str = f"P{f.location.paragraph_index + 1}" if f.location.paragraph_index is not None else "正文"
    tbl_str = f"表 #{f.location.table_index + 1}" if f.location.table_index is not None else "表格"

    # --- Engine 1: MATH ---
    if rid == "MATH-001":
        col = ev.get("column", "")
        row = ev.get("row_label", "合计")
        obs = ev.get("observed", "")
        exp = ev.get("expected", "")
        delta = ev.get("delta", "")
        if "column" in t.lower():
            return (
                "合计列加总错误",
                f"行「{row}」的「{col}」列报告为 {obs}，但左侧各列之和为 {exp}（差值 {delta}）。",
                f"请重新核算行「{row}」的横向合计，期望值为 {exp}。",
            )
        return (
            "合计行加总错误",
            f"「{col}」列中「{row}」行报告为 {obs}，但明细行之和为 {exp}（差值 {delta}）。",
            f"请核对「{col}」列的「{row}」单元格，期望值为 {exp}。",
        )

    if rid == "MATH-002":
        col = ev.get("column", "")
        obs = ev.get("observed_sum", "")
        exp = ev.get("expected_sum", "100")
        delta = ev.get("delta", "")
        return (
            "占比列加总不等于 100%",
            f"占比列「{col}」各项相加为 {obs}（期望为 {exp}，差值 {delta}）。",
            f"请检查「{col}」列的构成比例，合计应等于 {exp}。",
        )

    if rid == "MATH-003":
        pval = ev.get("p_value", "")
        obs_s = ev.get("observed_stars", 0)
        exp_s = ev.get("expected_stars", 0)
        stars_txt = "*" * int(exp_s) if isinstance(exp_s, int) and exp_s > 0 else "无星号"
        if "Coefficient" in t:
            coef = ev.get("coefficient_cell", "")
            return (
                "系数星号与相邻 p 值矛盾",
                f"系数「{coef}」标了 {obs_s} 颗星，但相邻 p={pval} 按图例应标 {exp_s} 颗星。",
                f"请将「{coef}」的显著性星号与 p={pval} 对齐（应为：{stars_txt}）。",
            )
        return (
            "p 值与显著性星号矛盾",
            f"单元格中 p={pval} 标了 {obs_s} 颗星，但表注阈值图例对应 {exp_s} 颗星。",
            f"请将 p={pval} 的显著性星号修正为：{stars_txt}。",
        )

    if rid == "MATH-004":
        row = ev.get("row_label", "")
        obs = ev.get("observed_change", "")
        exp = ev.get("expected_change", "")
        base = ev.get("base", "")
        curr = ev.get("current", "")
        return (
            "衍生增幅/百分点计算错误",
            f"行「{row}」从 {base} 变动到 {curr}，表中报告为 {obs}，重算期望约为 {exp}。",
            f"请重新计算「{row}」的同比/环比或百分点变动，期望约为 {exp}。",
        )

    if rid == "MATH-005":
        if "ordering" in t.lower():
            return (
                "描述性统计量大小顺序不可能",
                f"行「{ev.get('row_label', '')}」中统计量大小顺序矛盾（例如最小值大于中位数/均值/最大值）。",
                "请核对描述性统计表的 Min、Median、Mean、Max 列是否错位。",
            )
        if "Negative" in t:
            return (
                "离散度/误差指标出现负值",
                f"列「{ev.get('column', '')}」出现不可能的负值 {ev.get('observed', '')}。",
                f"离散度/误差指标「{ev.get('column', '')}」必须大于等于 0。",
            )
        if "Adjusted" in t:
            return (
                "调整后 R² 大于 R²",
                f"报告的调整后 R²={ev.get('adj_r2', '')} 大于 R²={ev.get('r2', '')}，在数学上不可能成立。",
                "请检查 R² 与调整后 R² 行是否写反或录错。",
            )
        if "R-squared" in t:
            return (
                "决定系数 R² 超过 1",
                f"列「{ev.get('column', '')}」报告为 {ev.get('observed', '')}，超过理论上限 {ev.get('max_allowed', 1)}。",
                "请核对该列 R² 数值是否混用百分数或录错。",
            )
        if "Correlation" in t:
            return (
                "相关系数超出 [-1, 1]",
                f"列「{ev.get('column', '')}」报告为 {ev.get('observed', '')}，超出合法范围 [-1, 1]。",
                "相关系数必须落在 [-1, 1] 区间内。",
            )
        if "p-value" in t:
            return (
                "p 值超出 [0, 1]",
                f"列「{ev.get('column', '')}」报告了不可能的 p 值 {ev.get('observed', '')}。",
                "合法的 p 值必须落在 [0, 1] 区间内。",
            )
        return (
            "受界指标超出合法范围",
            f"列「{ev.get('column', '')}」报告为 {ev.get('observed', '')}，超出合法边界 {ev.get('bounds', '')}。",
            "请核对该指标是否存在单位误用或计算错误。",
        )

    if rid == "MATH-006":
        col = ev.get("column", "")
        decs = ev.get("decimal_counts", [])
        samples = ", ".join(str(x) for x in ev.get("samples", [])[:4])
        return (
            "同列小数位数不统一",
            f"列「{col}」混用了不同的小数位数 {decs}（示例：{samples}）。",
            f"建议统一「{col}」列的小数位数以符合出版规范。",
        )

    if rid == "MATH-007":
        t_calc = ev.get("computed_abs_t", "")
        coef = ev.get("coef", "")
        se = ev.get("se", "")
        if "reported t-statistic" in t:
            return (
                "回归系数/标准误与报告的 t 值不符",
                f"|{coef} / {se}| = {t_calc}，但表中报告的 t 值为 {ev.get('reported_t', '')}。",
                "请核对该行的回归系数、标准误与 t 值是否一致。",
            )
        if "Stacked" in t:
            return (
                "堆叠回归表星号与 coef/(SE) 不符",
                f"变量「{ev.get('variable', '')}」的 |coef/SE|={t_calc}，与其标注的 {ev.get('stars', '')} 颗星明显矛盾。",
                "请确认括号内是标准误（SE）还是 t 值，或修正显著性星号。",
            )
        return (
            "回归显著性星号与 coef/SE 不符",
            f"该行标注了 {ev.get('stars', '')} 颗星，但 |{coef} / {se}| = {t_calc} 远低于对应显著性阈值。",
            "请检查标准误（SE）或显著性星号标注是否正确。",
        )

    if rid == "MATH-008":
        lo = ev.get("lower", "")
        hi = ev.get("upper", "")
        if "outside" in t.lower():
            est = ev.get("estimate", "")
            return (
                "点估计落在置信区间之外",
                f"点估计值 {est} 超出了其自身报告的置信区间 [{lo}, {hi}]。",
                f"请核对点估计值 {est} 与置信区间 [{lo}, {hi}] 是否抄错。",
            )
        return (
            "置信区间上下界倒挂",
            f"置信区间 [{lo}, {hi}] 的下界大于上界，在数学上不可能成立。",
            f"请检查区间上下界顺序（是否应为 [{hi}, {lo}]）。",
        )

    # --- Engine 2: RECON ---
    if rid == "RECON-001":
        return (
            "正文数值与对应表格冲突",
            f"正文在「{ev.get('row_label', '')}」（{ev.get('column', '')}）处报告 {ev.get('observed', '')}，但 {ev.get('table', tbl_str)} 为 {ev.get('expected', '')}。",
            f"请将正文数值 {ev.get('observed', '')} 与表格数值 {ev.get('expected', '')} 核对统一。",
        )

    if rid == "RECON-002":
        if "upward" in t.lower() or "negative table value" in t.lower():
            return (
                "正文上涨动词与表格负值矛盾",
                f"正文使用上涨/增长词「{ev.get('direction_word', '')}」描述 {ev.get('observed', '')}，但表格值为负数 {ev.get('table_cell', '')}。",
                f"请核实实际是下降（{ev.get('table_cell', '')}）还是表格符号有误。",
            )
        if "downward" in t.lower() or "positive table value" in t.lower():
            return (
                "正文下降动词与表格正值矛盾",
                f"正文使用下降/降低词「{ev.get('direction_word', '')}」描述 {ev.get('observed', '')}，但表格值为正数 {ev.get('table_cell', '')}。",
                f"请核实实际是增长（{ev.get('table_cell', '')}）还是表格符号有误。",
            )
        if "source data" in t.lower():
            return (
                "文档表格与源数据正负号相反",
                f"表格单元格（{ev.get('row_label', '')}, {ev.get('column', '')}）为 {ev.get('observed', '')}，与源数据「{ev.get('data_source', '')}」的值 {ev.get('source_value', '')} 符号相反。",
                f"请修正正负号以与源数据（{ev.get('source_value', '')}）一致。",
            )
        return (
            "正文与表格正负号相反",
            f"正文报告 {ev.get('observed', '')}，但表格 {ev.get('table', tbl_str)} 显示相反符号 {ev.get('expected', '')}。",
            f"请核对正负号是否写反（表格值：{ev.get('expected', '')}）。",
        )

    if rid == "RECON-003":
        if "source data" in t.lower():
            return (
                "表格与源数据存在 100 倍百分比量级错误",
                f"表格单元格（{ev.get('row_label', '')}, {ev.get('column', '')}）为 {ev.get('observed', '')}，与源数据「{ev.get('data_source', '')}」的值 {ev.get('source_value', '')} 相差 100 倍。",
                "请检查小数与百分数换算（如 0.852 应写为 85.2% 而非 0.852%）。",
            )
        return (
            "正文与表格存在 100 倍百分比量级错误",
            f"正文报告 {ev.get('observed', '')}，与 {ev.get('table', tbl_str)} 的 {ev.get('table_cell', ev.get('expected', ''))} 相差 100 倍。",
            "请检查小数与百分数换算，确保与表格口径一致。",
        )

    if rid == "RECON-004":
        if "source dataset" in t.lower():
            return (
                "正文样本量 N 与源数据行数不符",
                f"正文声明总样本量 N={ev.get('document_n', '')}，但源数据文件「{ev.get('data_source', '')}」共有 {ev.get('dataset_rows', '')} 行。",
                "请确认是否做过样本筛选，或同步更新样本量 N。",
            )
        return (
            "样本量 N 前后矛盾",
            f"文档在同一口径（{ev.get('scope', '')}）下出现多个冲突样本量：{ev.get('values', [])}。",
            "请核对并统一全文该口径下的样本量表述。",
        )

    if rid == "RECON-005":
        if "Descriptive" in t:
            return (
                "描述性统计值与源数据重算结果不符",
                f"表格（{ev.get('variable', '')}, {ev.get('stat', '')}）报告为 {ev.get('observed', '')}，但从源数据重算为 {ev.get('recomputed', '')}。",
                f"请核对该描述性统计指标（重算值：{ev.get('recomputed', '')}）。",
            )
        return (
            "文档表格与外部源数据数值冲突",
            f"{ev.get('table', tbl_str)}（{ev.get('row_label', '')}, {ev.get('column', '')}）报告为 {ev.get('observed', '')}，但源数据「{ev.get('data_source', '')}」为 {ev.get('source_value', '')}。",
            f"请将表格值更新为与源数据一致的 {ev.get('source_value', '')}。",
        )

    if rid == "RECON-006":
        if "Descriptive" in t:
            return (
                "描述性统计四舍五入错位",
                f"表格（{ev.get('variable', '')}, {ev.get('stat', '')}）写为 {ev.get('observed', '')}，重算值 {ev.get('recomputed', '')} 正确舍入应为 {ev.get('expected_rounded', '')}。",
                f"请将舍入结果修正为 {ev.get('expected_rounded', '')}。",
            )
        if "source data" in t.lower():
            return (
                "表格相对源数据四舍五入错位",
                f"表格为 {ev.get('observed', '')}，但源数据值 {ev.get('source_value', '')} 正确舍入应为 {ev.get('expected_rounded', '')}。",
                f"请将单元格修正为 {ev.get('expected_rounded', '')}。",
            )
        return (
            "正文与表格之间四舍五入错位",
            f"正文写为 {ev.get('observed', '')}，但表格值 {ev.get('table_cell', '')} 正确舍入应为 {ev.get('expected_rounded', '')}。",
            f"请将正文中的舍入数值从 {ev.get('observed', '')} 修正为 {ev.get('expected_rounded', '')}。",
        )

    if rid == "RECON-007":
        return (
            "正文与表格单位/量级换算错误",
            f"正文写为 {ev.get('prose_value', '')}（单位 '{ev.get('prose_unit', '')}'），但表格声明单位为 '{ev.get('table_unit', '')}'（数值 {ev.get('table_value', '')}，相差 {ev.get('scale_ratio', '')} 倍）。",
            f"请将正文单位修正为 '{ev.get('table_unit', '')}' 或按比例正确换算数值。",
        )

    if rid == "RECON-008":
        metric = str(ev.get("metric", "")).upper()
        obs = ev.get("observed", "")
        exp = ev.get("expected", "")
        return (
            "摘要与正文核心指标数值不一致",
            f"摘要报告 {metric} = {obs}（{p_str}），但正文报告为 {exp}。",
            f"请同步更新摘要与正文中的 {metric} 数值（{obs} vs {exp}）。",
        )

    # --- Engine 3: CITE ---
    if rid == "CITE-001":
        ref_id = ev.get("referenced_id", "")
        kind_zh = "图" if "Figure" in t else "表"
        return (
            f"{kind_zh}交叉引用断链",
            f"正文 {p_str} 引用了 {ref_id}，但全文找不到对应的标题。",
            f"请补充 {ref_id} 的标题或修正 {p_str} 中的交叉引用编号。",
        )

    if rid == "CITE-002":
        kind_zh = "图" if ev.get("kind") == "Figure" else "表"
        if "Duplicate" in t:
            return (
                f"{kind_zh}编号重复",
                f"{kind_zh} {ev.get('id', '')} 在全文中重复出现了 {ev.get('count', 2)} 次。",
                f"请重新编排重复的{kind_zh}编号。",
            )
        if "gap" in t.lower():
            return (
                f"{kind_zh}编号跳号",
                f"{kind_zh}编号跳过了 {', '.join(str(x) for x in ev.get('missing', []))}（当前已声明：{ev.get('declared', [])}）。",
                f"请按顺序连续重排{kind_zh}编号。",
            )
        return (
            f"孤儿{kind_zh}（正文从未引用）",
            f"{kind_zh} {ev.get('id', '')}（{ev.get('caption') or '无标题'}）从未在正文中被引用。",
            f"请在正文中引用{kind_zh} {ev.get('id', '')}，或将其移至附录。",
        )

    if rid == "CITE-003":
        if "BibTeX" in t:
            if "missing from bibliography" in t:
                return (
                    "正文 BibTeX 引文在参考文献中缺失",
                    f"正文 \\cite{{{ev.get('cite_key', '')}}}（{p_str}）在 .bib / 参考文献中找不到对应条目。",
                    f"请在 .bib 文件中补充条目 '{ev.get('cite_key', '')}' 或修正引用键拼写。",
                )
            return (
                "正文含 BibTeX 引文但缺失参考文献文件",
                "正文中检测到 LaTeX \\cite 引文，但未加载到对应的 .bib 文件或 thebibliography 环境。",
                "请补充同名 .bib 文件，或在 --data 中传入 .bib 路径。",
            )
        if "section is missing" in t:
            return (
                "正文含引文但缺失参考文献章节",
                "正文中检测到多处引文，但文档未包含 References / 参考文献 章节。",
                "请补充包含全部引文的参考文献章节。",
            )
        if "numeric citation" in t:
            return (
                "正文数字引文在参考文献中缺失",
                f"正文引文 {ev.get('cite_key', '')}（{p_str}）在参考文献中不存在（当前共 {ev.get('total_references', 0)} 条）。",
                f"请在参考文献中补充条目 {ev.get('cite_key', '')} 或修正引文编号。",
            )
        if "author-year" in t:
            return (
                "正文作者-年份引文在参考文献中缺失",
                f"正文引文「{ev.get('citation', '')}」（{p_str}）在参考文献中没有匹配条目。",
                f"请在参考文献中补充「{ev.get('citation', '')}」或检查拼写与年份。",
            )
        return (
            "参考文献条目在正文中从未引用",
            f"参考文献第 #{ev.get('reference_index', '')} 条（'{str(ev.get('raw_text', ''))[:60]}...'）未在正文中被引用。",
            "请在正文中引用该文献，或从参考文献列表中删除。",
        )

    if rid == "CITE-004":
        if "offline" in t.lower():
            return (
                "在线文献核验部分离线",
                f"{ev.get('offline_failures', 0)}/{ev.get('total_references', 0)} 条文献因网络不可用或超时未能完成在线核验（已优雅降级）。",
                "请在联网环境下重新运行 --verify-citations 完成核验。",
            )
        if "different paper title" in t:
            return (
                "DOI 指向了另一篇不同论文",
                f"第 #{ev.get('reference_index', '')} 条文献的 DOI '{ev.get('doi', '')}' 实际解析为「{ev.get('resolved_title', '')}」，与文稿标题不符。",
                "请检查该 DOI 是否从其他论文误复制粘贴。",
            )
        if "year contradicts" in t:
            return (
                "文献年份与数据库记录不符",
                f"文稿记录年份为 {ev.get('draft_year', '')}，但官方数据库记录为 {ev.get('resolved_year', '')}（标题：{ev.get('resolved_title', '')}）。",
                f"请核实发表年份是否应为 {ev.get('resolved_year', '')}。",
            )
        return (
            "无法核验或疑似伪造文献",
            f"第 #{ev.get('reference_index', '')} 条文献未在 {ev.get('api', '公共数据库')} 中检索到：'{ev.get('doi') or ev.get('arxiv_id') or ev.get('title_guess')}'。",
            "请人工核实该文献的 DOI / arXiv ID 或标题是否拼写错误。",
        )

    if rid == "CITE-005":
        if "missing publication year" in t:
            return (
                "参考文献缺少年份",
                f"第 #{ev.get('reference_index', '')} 条文献未能识别出 4 位发表年份。",
                "请补全发表年份以符合 APA / GB/T 7714 格式。",
            )
        if "truncated" in t:
            return (
                "参考文献条目残缺",
                f"第 #{ev.get('reference_index', '')} 条文献内容过短，疑似不完整。",
                "请补全作者、年份、标题与刊物信息。",
            )
        return (
            "参考文献构成统计汇总",
            (
                f"共 {ev.get('total', 0)} 篇文献：英文 {ev.get('en_count', 0)} 篇（{ev.get('en_pct', 0)}%），"
                f"中文 {ev.get('zh_count', 0)} 篇（{ev.get('zh_pct', 0)}%），"
                f"近 5 年（≥{ev.get('recent_5y_cutoff', '')}）：{ev.get('recent_5y_count', 0)}/{ev.get('total', 0)}（{ev.get('recent_5y_pct', 0)}%）。"
            ),
            "请结合目标期刊或课程要求检查中英文及近 5 年文献占比。",
        )

    if rid == "CITE-006":
        if "DOI" in t:
            return (
                "参考文献重复（DOI 相同）",
                f"第 #{ev.get('duplicate_index', '')} 条与第 #{ev.get('first_index', '')} 条文献具有完全相同的 DOI '{ev.get('doi', '')}'。",
                f"请删除重复的第 #{ev.get('duplicate_index', '')} 条并同步更新正文引用。",
            )
        return (
            "参考文献重复（标题与年份相同）",
            f"第 #{ev.get('duplicate_index', '')} 条与第 #{ev.get('first_index', '')} 条重复：「{ev.get('title', '')}」（{ev.get('year', '')}）。",
            f"请合并或删除重复的第 #{ev.get('duplicate_index', '')} 条文献。",
        )

    # --- Engine 4: STYLE ---
    if rid == "STYLE-001":
        if "tracked changes" in t:
            return (
                "检测到未接受的 Word 修订记录",
                f"段落 {p_str} 包含尚未接受或拒绝的修订插入/删除痕迹。",
                "终稿提交前请接受或拒绝全部 Word 修订。",
            )
        if "comment" in t:
            return (
                "检测到未删除的 Word 审阅批注",
                f"段落 {p_str} 仍挂有未解决的审阅批注。",
                "导出终稿前请解决并删除全部草稿批注。",
            )
        if "highlight" in t:
            hls = ", ".join(str(x) for x in ev.get("highlights", []))
            return (
                "正文残留荧光高亮或底纹",
                f"段落 {p_str} 残留文字高亮/底纹（{hls}）。",
                "请清除正文中的草稿高亮和底纹颜色。",
            )
        colors = ", ".join(str(x) for x in ev.get("colors", []))
        return (
            "正文残留彩色草稿文字",
            f"段落 {p_str} 含有非黑色正文文字（{colors}）。",
            "终稿提交前请将正文文字统一恢复为纯黑/自动颜色。",
        )

    if rid == "STYLE-002":
        parts = []
        if ev.get("vertical_border_cells"):
            parts.append(f"多余竖线边框（{ev['vertical_border_cells']} 个单元格）")
        if ev.get("shaded_cells"):
            colors = ", ".join(f"#{c}" for c in ev.get("shading_colors", [])[:4])
            parts.append(f"彩色底纹（{ev['shaded_cells']} 个单元格：{colors}）")
        return (
            "不符合学术三线表规范",
            f"{tbl_str}（{ev.get('caption') or '无标题'}）违反三线表要求：{'；'.join(parts)}。",
            "请移除多余竖线边框和单元格底纹以符合学术三线表规范。",
        )

    if rid == "STYLE-003":
        matched = ev.get("matched", "")
        if "table cell" in t:
            return (
                "表格单元格残留占位符或断链域报错",
                f"{tbl_str} 单元格内残留「{matched}」。",
                f"请补全或删除占位符「{matched}」。",
            )
        return (
            "正文残留占位符或 Word 断链域报错",
            f"段落 {p_str} 中发现「{matched}」。",
            f"终稿前请替换或解决「{matched}」。",
        )

    if rid == "STYLE-004":
        if "Duplicate" in t:
            return (
                "章节编号重复",
                f"章节编号「{ev.get('section_id', '')}」重复出现：「{ev.get('first_heading', '')}」与「{ev.get('duplicate_heading', '')}」。",
                f"请重新编号重复的「{ev.get('section_id', '')}」章节。",
            )
        return (
            "标题层级跳级",
            f"标题「{ev.get('heading', '')}」从 H{ev.get('previous_level', '')} 直接跳到了 H{ev.get('current_level', '')}。",
            f"建议将该标题层级调整为 H{int(ev.get('previous_level', 1)) + 1} 或补充中间层级。",
        )

    if rid == "STYLE-005":
        if "brackets" in t:
            unbal = ", ".join(str(x) for x in ev.get("unbalanced", []))
            return (
                "括号未闭合或不匹配",
                f"段落 {p_str} 存在未成对的括号（{unbal}）。",
                f"请检查并补全 {p_str} 中的 {unbal} 括号。",
            )
        return (
            "中文句内混用英文标点",
            f"段落 {p_str} 的中文字符之间混用了英文标点（'{ev.get('snippet', '')}'）。",
            "建议在中文正文中统一使用全角中文标点（，/。）。",
        )

    meta = RULES_BY_ID.get(rid, {})
    return (str(meta.get("name_zh") or f.title), f.message, f.suggestion)


def localize_report_findings(report: AuditReport, lang: str) -> AuditReport:
    """In-place localize every Finding in report when lang == 'zh', preserving EN originals."""
    if lang != "zh":
        return report
    for f in report.findings:
        if f.i18n_en is None and not any("\u4e00" <= ch <= "\u9fff" for ch in f.title):
            f.i18n_en = (f.title, f.message, f.suggestion)
        t_zh, m_zh, s_zh = localize_finding(f, "zh")
        f.title = t_zh
        f.message = m_zh
        f.suggestion = s_zh
    return report
