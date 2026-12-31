"""Engine 1: Table arithmetic & statistical self-consistency (MATH-001 .. MATH-007)."""

from __future__ import annotations

import re
from decimal import Decimal

from reviewer0.engines.base import AuditContext
from reviewer0.extractors.numbers import ParsedNumber, normalize_minus, parse_cell_number
from reviewer0.models import CellIR, Finding, Location, Severity, TableIR

TOTAL_LABEL_RE = re.compile(
    r"^\s*(?:grand\s+total|total|subtotal|sub-total|sum|overall\s+total|合计|总计|小计|汇总)(?:\s*[\(（][^\)）]{1,24}[\)）])?\s*[:：]?\s*$",
    re.IGNORECASE,
)
PANEL_BANNER_RE = re.compile(
    r"^\s*(?:panel\s+[a-z0-9]|part\s+[a-z0-9]|section\s+[a-z0-9]|面板\s*[a-z0-9一二三四五])",
    re.IGNORECASE,
)
NON_SUMMABLE_COL_RE = re.compile(
    r"(?:mean|avg|average|median|std|sd|st\.?\s*dev|var|min|max|ratio|rate|pe|pb|roe|roa|irr|"
    r"index|score|year|p-?val|t-?stat|z-?stat|yoy|qoq|mom|growth|change|diff|margin|return|yield|"
    r"均值|平均|中位数|标准差|方差|最小|最大|比率|指数|评分|年份|同比|环比|增长|增幅|变动|收益率|利润率)",
    re.IGNORECASE,
)
SHARE_COL_RE = re.compile(
    r"(?:share|weight|proportion|composition|allocation|pct\s+of\s+total|%\s*of\s+total|"
    r"占比|比重|构成|权重|份额|比例)",
    re.IGNORECASE,
)
SHARE_EXCLUDE_RE = re.compile(
    r"(?:cumul|累计|yoy|qoq|mom|同比|环比|growth|change|diff|增长|增幅|变动|margin|return|rate|收益率|利润率)",
    re.IGNORECASE,
)
MULTI_SELECT_RE = re.compile(
    r"(?:multiple\s*choice|multi-?select|select\s+all|check\s+all|多选|复选)",
    re.IGNORECASE,
)
PVAL_COL_RE = re.compile(r"(?:^p$|^p[-_\s]?val|p值|显著性|\bsig\.?$)", re.IGNORECASE)
CHANGE_COL_RE = re.compile(
    r"(?:change|diff|delta|yoy|qoq|mom|growth|增幅|增速|同比|环比|变动|变化|涨跌)",
    re.IGNORECASE,
)
COUNT_OR_ID_COL_RE = re.compile(
    r"(?:^n$|obs|observations|count|sample|year|yr|id|rank|no\.?|#|样本量|观测|年份|序号|排名|数量|频数)",
    re.IGNORECASE,
)
COEF_COL_RE = re.compile(r"(?:coef|coeff|beta|estimate|β|系数|估计值)", re.IGNORECASE)
SE_COL_RE = re.compile(r"(?:^se$|std\.?\s*err|standard\s+error|标准误)", re.IGNORECASE)
TSTAT_COL_RE = re.compile(r"(?:^t$|^z$|t-?stat|z-?stat|t值|z值)", re.IGNORECASE)

# Note legend parser e.g. "* p < 0.05, ** p < 0.01, *** p < 0.001"
LEGEND_STAR_RE = re.compile(
    r"(\*{1,3})\s*(?:denotes?|indicates?|means?|:|=)?\s*p\s*[<≤]\s*(0?\.\d+)",
    re.IGNORECASE,
)
INLINE_P_STAR_RE = re.compile(
    r"\bp\s*=\s*(0?\.\d+)\s*(\*{1,3})",
    re.IGNORECASE,
)
PAREN_IS_T_OR_P_RE = re.compile(
    r"(?:(?:parenthes(?:es|is)|brackets?|括号内|括号中)[^.\n。]{0,40}(?:t-?stat|z-?stat|p-?val|t\s*值|z\s*值|p\s*值))"
    r"|(?:(?:t-?stat(?:istic)?s?|z-?stat(?:istic)?s?|p-?values?|t\s*值|z\s*值|p\s*值)[^.\n。]{0,30}(?:in\s+parenthes(?:es|is)|in\s+brackets?|在括号|于括号))",
    re.IGNORECASE,
)


def _rounding_tolerance(nums: list[ParsedNumber]) -> Decimal:
    if not nums:
        return Decimal("0.01")
    min_dec = min(n.decimals for n in nums)
    unit_step = Decimal("10") ** (-min_dec)
    return Decimal("0.5") * unit_step * Decimal(max(1, len(nums)))


def _cell_at(row: list[CellIR], col_idx: int) -> CellIR | None:
    if 0 <= col_idx < len(row):
        return row[col_idx]
    return None


def _is_banner_row(row: list[CellIR]) -> bool:
    if not row:
        return True
    first = row[0].text.strip()
    if PANEL_BANNER_RE.match(first):
        return True
    if row[0].col_span > 1 and all(c.is_merged_continuation or not c.text.strip() for c in row[1:]):
        return True
    # Only first cell has text, all remaining cells empty
    return bool(first) and all(not c.text.strip() for c in row[1:])


def _parse_star_thresholds(note: str | None) -> dict[int, Decimal]:
    """Return mapping {stars_count: max_p_threshold}."""
    defaults = {1: Decimal("0.10"), 2: Decimal("0.05"), 3: Decimal("0.01")}
    if not note:
        return defaults
    found: dict[int, Decimal] = {}
    for stars_s, thresh_s in LEGEND_STAR_RE.findall(note):
        try:
            found[len(stars_s)] = Decimal(thresh_s)
        except Exception:
            continue
    return found if found else defaults


def _expected_stars(p_val: Decimal, thresholds: dict[int, Decimal]) -> int:
    # Check highest star tier first (3 -> 2 -> 1)
    for k in sorted(thresholds.keys(), reverse=True):
        if p_val < thresholds[k]:
            return k
    return 0


class MathCheckEngine:
    name = "math"

    def run(self, ctx: AuditContext) -> list[Finding]:
        findings: list[Finding] = []
        src = ctx.document.source_path
        for table in ctx.document.tables:
            if not table.rows:
                continue
            findings.extend(self._check_totals(table, src))
            findings.extend(self._check_share_sums(table, src))
            findings.extend(self._check_pvalues_and_stars(table, src))
            findings.extend(self._check_derived_changes(table, src))
            findings.extend(self._check_stat_bounds(table, src))
            findings.extend(self._check_decimal_precision(table, src))
            findings.extend(self._check_regression_coef_se(table, src))
        findings.extend(self._check_confidence_intervals(ctx))
        return findings

    def _loc(self, table: TableIR, src: str, row: int | None = None, col: int | None = None) -> Location:
        return Location(
            source_file=src,
            paragraph_index=table.paragraph_index,
            table_index=table.index,
            row=row,
            col=col,
            section=" > ".join(table.section_path) if table.section_path else None,
        )

    def _check_totals(self, table: TableIR, src: str) -> list[Finding]:
        """MATH-001: Total / Subtotal row or column arithmetic check."""
        findings: list[Finding] = []
        headers = table.flat_headers
        num_cols = max((len(r) for r in table.rows), default=0)

        # 1) Row totals segmented by panels/subtotals
        panel_start = 0
        for r_idx, row in enumerate(table.rows):
            if _is_banner_row(row):
                panel_start = r_idx + 1
                continue
            label = row[0].text.strip()
            if not TOTAL_LABEL_RE.match(label):
                continue

            is_grand = bool(re.search(r"grand\s+total|总计", label, re.IGNORECASE))
            constituent_rows: list[list[CellIR]] = []
            for prev_i in range(0 if is_grand else panel_start, r_idx):
                prev_row = table.rows[prev_i]
                if _is_banner_row(prev_row):
                    continue
                prev_label = prev_row[0].text.strip()
                if TOTAL_LABEL_RE.match(prev_label):
                    # If this is a Grand Total and there are Subtotals, avoid double counting
                    if is_grand:
                        constituent_rows = []
                        break
                    continue
                constituent_rows.append(prev_row)

            # Fallback for Grand Total with subtotals: sum only the Subtotal rows
            if is_grand and not constituent_rows:
                constituent_rows = [
                    table.rows[i]
                    for i in range(r_idx)
                    if re.match(r"^\s*(?:subtotal|sub-total|小计)\s*$", table.rows[i][0].text.strip(), re.IGNORECASE)
                ]

            if len(constituent_rows) >= 2:
                for c_idx in range(1, num_cols):
                    col_header = headers[c_idx] if c_idx < len(headers) else f"Col {c_idx + 1}"
                    is_share_col = bool(SHARE_COL_RE.search(col_header))
                    if NON_SUMMABLE_COL_RE.search(col_header) and not is_share_col:
                        continue
                    total_cell = _cell_at(row, c_idx)
                    if total_cell is None or total_cell.is_merged_continuation:
                        continue
                    parsed_total = parse_cell_number(total_cell.text)
                    if parsed_total is None or parsed_total.is_inequality or parsed_total.is_parenthesized:
                        continue
                    # Skip non-share percentage columns (e.g., YoY growth rates)
                    if parsed_total.is_percent and not is_share_col:
                        continue

                    part_nums: list[ParsedNumber] = []
                    for p_row in constituent_rows:
                        c = _cell_at(p_row, c_idx)
                        if c is None or c.is_merged_continuation:
                            continue
                        pn = parse_cell_number(c.text)
                        if pn is not None and not pn.is_inequality and not pn.is_parenthesized:
                            part_nums.append(pn)

                    if len(part_nums) < 2:
                        continue

                    expected_sum = sum((p.value for p in part_nums), Decimal("0"))
                    tol = _rounding_tolerance([*part_nums, parsed_total])
                    diff = parsed_total.value - expected_sum
                    if abs(diff) > tol + Decimal("1e-9"):
                        findings.append(
                            Finding(
                                rule_id="MATH-001",
                                engine="math",
                                severity=Severity.CRITICAL,
                                title="Total row arithmetic mismatch",
                                message=(
                                    f"In column '{col_header}', row '{label}' reports {parsed_total.raw}, "
                                    f"but constituent rows sum to {expected_sum} (diff {diff:+})."
                                ),
                                location=self._loc(table, src, row=r_idx, col=c_idx),
                                evidence={
                                    "column": col_header,
                                    "row_label": label,
                                    "observed": parsed_total.value,
                                    "expected": expected_sum,
                                    "delta": diff,
                                    "tolerance": tol,
                                    "constituent_count": len(part_nums),
                                },
                                suggestion=f"Verify the '{label}' cell in column '{col_header}'; expected {expected_sum}.",
                            )
                        )

            panel_start = r_idx + 1

        # 2) Column total (e.g. rightmost column titled Total / 合计)
        for c_idx in range(2, len(headers)):
            if not TOTAL_LABEL_RE.match(headers[c_idx]):
                continue
            for r_idx, row in enumerate(table.rows):
                if _is_banner_row(row):
                    continue
                total_cell = _cell_at(row, c_idx)
                if total_cell is None or total_cell.is_merged_continuation:
                    continue
                parsed_total = parse_cell_number(total_cell.text)
                if parsed_total is None or parsed_total.is_inequality or parsed_total.is_parenthesized:
                    continue
                parts: list[ParsedNumber] = []
                for prev_c in range(1, c_idx):
                    hdr = headers[prev_c] if prev_c < len(headers) else ""
                    if NON_SUMMABLE_COL_RE.search(hdr) and not SHARE_COL_RE.search(hdr):
                        parts = []
                        break
                    cell = _cell_at(row, prev_c)
                    if cell is None:
                        continue
                    pn = parse_cell_number(cell.text)
                    if pn is not None and not pn.is_inequality and not pn.is_parenthesized:
                        parts.append(pn)
                if len(parts) < 2:
                    continue
                expected = sum((p.value for p in parts), Decimal("0"))
                tol = _rounding_tolerance([*parts, parsed_total])
                diff = parsed_total.value - expected
                if abs(diff) > tol + Decimal("1e-9"):
                    findings.append(
                        Finding(
                            rule_id="MATH-001",
                            engine="math",
                            severity=Severity.CRITICAL,
                            title="Total column arithmetic mismatch",
                            message=(
                                f"Row '{row[0].text.strip()}' column '{headers[c_idx]}' reports "
                                f"{parsed_total.raw}, but preceding columns sum to {expected} (diff {diff:+})."
                            ),
                            location=self._loc(table, src, row=r_idx, col=c_idx),
                            evidence={
                                "row_label": row[0].text.strip(),
                                "column": headers[c_idx],
                                "observed": parsed_total.value,
                                "expected": expected,
                                "delta": diff,
                            },
                            suggestion=f"Recalculate horizontal total for row '{row[0].text.strip()}'; expected {expected}.",
                        )
                    )
        return findings

    def _check_share_sums(self, table: TableIR, src: str) -> list[Finding]:
        """MATH-002: Percentage share column sum != 100%."""
        findings: list[Finding] = []
        note_and_cap = f"{table.caption or ''} {table.note or ''}"
        if MULTI_SELECT_RE.search(note_and_cap):
            return findings

        headers = table.flat_headers
        for c_idx, col_header in enumerate(headers):
            if c_idx == 0:
                continue
            if not SHARE_COL_RE.search(col_header) or SHARE_EXCLUDE_RE.search(col_header):
                continue

            # Split into panels separated by banner or Total rows
            panels: list[list[tuple[int, ParsedNumber]]] = [[]]
            for r_idx, row in enumerate(table.rows):
                if _is_banner_row(row) or TOTAL_LABEL_RE.match(row[0].text.strip()):
                    if panels[-1]:
                        panels.append([])
                    continue
                cell = _cell_at(row, c_idx)
                if cell is None or cell.is_merged_continuation:
                    continue
                pn = parse_cell_number(cell.text)
                if pn is not None and not pn.is_inequality and not pn.is_parenthesized:
                    panels[-1].append((r_idx, pn))

            for panel in panels:
                if len(panel) < 2:
                    continue
                nums = [pn for _, pn in panel]
                total = sum((n.value for n in nums), Decimal("0"))
                has_pct_symbol = any(n.is_percent for n in nums) or "%" in col_header or "％" in col_header
                # Determine whether scale is 1.0 or 100.0
                if not has_pct_symbol and max(n.value for n in nums) <= Decimal("1") and total <= Decimal("1.5"):
                    target = Decimal("1")
                else:
                    target = Decimal("100")

                tol = _rounding_tolerance(nums)
                diff = total - target
                if abs(diff) > tol + Decimal("1e-9"):
                    sev = Severity.CRITICAL if abs(diff) > (Decimal("0.02") if target == 1 else Decimal("2")) else Severity.WARNING
                    findings.append(
                        Finding(
                            rule_id="MATH-002",
                            engine="math",
                            severity=sev,
                            title="Percentage share column does not sum to 100%",
                            message=(
                                f"Share column '{col_header}' sums to {total} "
                                f"(expected {target}, diff {diff:+})."
                            ),
                            location=self._loc(table, src, row=panel[0][0], col=c_idx),
                            evidence={
                                "column": col_header,
                                "observed_sum": total,
                                "expected_sum": target,
                                "delta": diff,
                                "row_count": len(nums),
                            },
                            suggestion=f"Check composition percentages in '{col_header}'; total should equal {target}.",
                        )
                    )
        return findings

    def _check_pvalues_and_stars(self, table: TableIR, src: str) -> list[Finding]:
        """MATH-003: p-value vs. significance stars contradiction."""
        findings: list[Finding] = []
        thresholds = _parse_star_thresholds(table.note)
        headers = table.flat_headers

        # Identify p-value columns
        p_cols = [i for i, h in enumerate(headers) if PVAL_COL_RE.search(h.strip())]

        for r_idx, row in enumerate(table.rows):
            if _is_banner_row(row):
                continue
            for c_idx, cell in enumerate(row):
                # Case A: Inline "p = 0.082**" anywhere in cell
                m_inline = INLINE_P_STAR_RE.search(cell.text)
                if m_inline:
                    p_val = Decimal(m_inline.group(1))
                    obs_stars = len(m_inline.group(2))
                    exp_stars = _expected_stars(p_val, thresholds)
                    if obs_stars != exp_stars:
                        findings.append(
                            Finding(
                                rule_id="MATH-003",
                                engine="math",
                                severity=Severity.CRITICAL,
                                title="p-value contradicts significance stars",
                                message=(
                                    f"Cell '{cell.text.strip()}' shows {obs_stars} star(s) for p={p_val}, "
                                    f"but threshold legend expects {exp_stars} star(s)."
                                ),
                                location=self._loc(table, src, row=r_idx, col=c_idx),
                                evidence={
                                    "p_value": p_val,
                                    "observed_stars": obs_stars,
                                    "expected_stars": exp_stars,
                                    "thresholds": thresholds,
                                },
                                suggestion=f"Update significance stars for p={p_val} to {'*' * exp_stars or 'none'}.",
                            )
                        )
                    continue

                # Case B: Dedicated p-value column with stars attached to p-value cell or adjacent coef cell
                if c_idx in p_cols:
                    pn = parse_cell_number(cell.text)
                    if pn is None or pn.value < 0 or pn.value > 1:
                        continue
                    # For inequality like "< 0.001", treat effective p as strictly less than pn.value
                    eff_p = pn.value - Decimal("1e-9") if (pn.is_inequality and pn.inequality_op in {"<", "≤"}) else pn.value
                    exp_stars = _expected_stars(eff_p, thresholds)

                    if pn.stars > 0 and pn.stars != exp_stars:
                        findings.append(
                            Finding(
                                rule_id="MATH-003",
                                engine="math",
                                severity=Severity.CRITICAL,
                                title="p-value contradicts attached significance stars",
                                message=(
                                    f"Cell '{cell.text.strip()}' has {pn.stars} star(s), "
                                    f"but p={pn.value} corresponds to {exp_stars} star(s)."
                                ),
                                location=self._loc(table, src, row=r_idx, col=c_idx),
                                evidence={
                                    "p_value": pn.value,
                                    "observed_stars": pn.stars,
                                    "expected_stars": exp_stars,
                                    "thresholds": thresholds,
                                },
                                suggestion=f"Fix stars on '{cell.text.strip()}' to match p={pn.value}.",
                            )
                        )
                    elif pn.stars == 0 and c_idx >= 2:
                        # Check if left-adjacent column (e.g. coefficient) has contradictory stars
                        left_cell = _cell_at(row, c_idx - 1)
                        if left_cell is not None:
                            left_pn = parse_cell_number(left_cell.text)
                            if left_pn is not None and left_pn.stars > 0 and left_pn.stars != exp_stars:
                                findings.append(
                                    Finding(
                                        rule_id="MATH-003",
                                        engine="math",
                                        severity=Severity.CRITICAL,
                                        title="Coefficient stars contradict reported p-value",
                                        message=(
                                            f"'{left_cell.text.strip()}' has {left_pn.stars} star(s), "
                                            f"but adjacent p-value '{cell.text.strip()}' implies {exp_stars} star(s)."
                                        ),
                                        location=self._loc(table, src, row=r_idx, col=c_idx - 1),
                                        evidence={
                                            "coefficient_cell": left_cell.text.strip(),
                                            "p_value": pn.value,
                                            "observed_stars": left_pn.stars,
                                            "expected_stars": exp_stars,
                                            "thresholds": thresholds,
                                        },
                                        suggestion=f"Align stars on '{left_cell.text.strip()}' with p={pn.value} ({'*' * exp_stars or 'no stars'}).",
                                    )
                                )
        return findings

    def _check_derived_changes(self, table: TableIR, src: str) -> list[Finding]:
        """MATH-004: Derived Change / YoY / Growth column arithmetic check."""
        findings: list[Finding] = []
        headers = table.flat_headers
        if len(headers) < 4:
            return findings

        for c_idx in range(3, len(headers)):
            hdr = headers[c_idx]
            if not CHANGE_COL_RE.search(hdr):
                continue
            # Use the two immediately preceding numeric columns as (base, current)
            base_c = c_idx - 2
            curr_c = c_idx - 1
            if CHANGE_COL_RE.search(headers[base_c]) or CHANGE_COL_RE.search(headers[curr_c]):
                continue

            for r_idx, row in enumerate(table.rows):
                if _is_banner_row(row):
                    continue
                b_cell = _cell_at(row, base_c)
                c_cell = _cell_at(row, curr_c)
                d_cell = _cell_at(row, c_idx)
                if not (b_cell and c_cell and d_cell):
                    continue
                b_num = parse_cell_number(b_cell.text)
                c_num = parse_cell_number(c_cell.text)
                d_num = parse_cell_number(d_cell.text)
                if not (b_num and c_num and d_num):
                    continue
                if any(x.is_inequality or x.is_parenthesized for x in (b_num, c_num, d_num)):
                    continue

                raw_diff = c_num.value - b_num.value
                rel_pct = (
                    ((c_num.value - b_num.value) / abs(b_num.value)) * Decimal("100")
                    if b_num.value != 0
                    else None
                )
                tol = Decimal("0.5") * (Decimal("10") ** (-d_num.decimals)) + Decimal("0.05")

                is_pct_change = d_num.is_percent or "%" in hdr or "％" in hdr or "增速" in hdr or "增幅" in hdr or "yoy" in hdr.lower() or "growth" in hdr.lower()
                is_pp_change = d_num.is_pp or "pp" in hdr.lower() or "百分点" in hdr

                if is_pp_change:
                    expected = raw_diff
                    ok = abs(d_num.value - expected) <= tol
                elif is_pct_change and not (b_num.is_percent and c_num.is_percent):
                    if rel_pct is None:
                        continue
                    expected = rel_pct
                    ok = abs(d_num.value - expected) <= tol
                else:
                    # Allow either exact difference or relative % when ambiguous
                    ok_diff = abs(d_num.value - raw_diff) <= tol
                    ok_rel = rel_pct is not None and abs(d_num.value - rel_pct) <= tol
                    ok = ok_diff or ok_rel
                    expected = rel_pct if (is_pct_change and rel_pct is not None) else raw_diff

                if not ok:
                    findings.append(
                        Finding(
                            rule_id="MATH-004",
                            engine="math",
                            severity=Severity.CRITICAL,
                            title="Derived change / growth rate mismatch",
                            message=(
                                f"Row '{row[0].text.strip()}' reports '{hdr}' = {d_num.raw}, "
                                f"but from {b_num.raw} to {c_num.raw} expected {expected:.2f}."
                            ),
                            location=self._loc(table, src, row=r_idx, col=c_idx),
                            evidence={
                                "row_label": row[0].text.strip(),
                                "base": b_num.value,
                                "current": c_num.value,
                                "observed_change": d_num.value,
                                "expected_change": round(expected, 4),
                            },
                            suggestion=f"Recalculate '{hdr}' for '{row[0].text.strip()}'; expected ~{expected:.2f}.",
                        )
                    )
        return findings

    def _check_stat_bounds(self, table: TableIR, src: str) -> list[Finding]:
        """MATH-005: Impossible statistical bounds & ordering checks."""
        findings: list[Finding] = []
        headers = table.flat_headers

        def _col_match(pattern: str) -> int | None:
            rx = re.compile(pattern, re.IGNORECASE)
            for idx, h in enumerate(headers):
                if rx.search(h.strip()):
                    return idx
            return None

        col_min = _col_match(r"^(?:min|minimum|最小值)$")
        col_med = _col_match(r"^(?:median|p50|中位数)$")
        col_mean = _col_match(r"^(?:mean|avg|average|均值|平均值)$")
        col_max = _col_match(r"^(?:max|maximum|最大值)$")

        # 1) Column-oriented checks per row
        for r_idx, row in enumerate(table.rows):
            if _is_banner_row(row):
                continue
            vals: dict[str, Decimal] = {}
            for name, c_idx in (("min", col_min), ("median", col_med), ("mean", col_mean), ("max", col_max)):
                if c_idx is not None:
                    cell = _cell_at(row, c_idx)
                    if cell:
                        pn = parse_cell_number(cell.text)
                        if pn and not pn.is_inequality and not pn.is_parenthesized:
                            vals[name] = pn.value

            pairs = [
                ("min", "median", col_min),
                ("median", "max", col_med),
                ("min", "mean", col_min),
                ("mean", "max", col_mean),
                ("min", "max", col_min),
            ]
            seen_pair = False
            for lo, hi, c_idx in pairs:
                if lo in vals and hi in vals and vals[lo] > vals[hi] + Decimal("1e-9"):
                    seen_pair = True
                    findings.append(
                        Finding(
                            rule_id="MATH-005",
                            engine="math",
                            severity=Severity.CRITICAL,
                            title="Impossible descriptive-statistics ordering",
                            message=(
                                f"Row '{row[0].text.strip()}' has {lo}={vals[lo]} > {hi}={vals[hi]}."
                            ),
                            location=self._loc(table, src, row=r_idx, col=c_idx),
                            evidence={"row_label": row[0].text.strip(), lo: vals[lo], hi: vals[hi]},
                            suggestion=f"Verify descriptive statistics for '{row[0].text.strip()}'; {lo} cannot exceed {hi}.",
                        )
                    )
                    if seen_pair:
                        break

            # Per-cell domain bounds based on column header
            for c_idx, cell in enumerate(row):
                if c_idx == 0 or c_idx >= len(headers):
                    continue
                hdr = headers[c_idx].strip()
                pn = parse_cell_number(cell.text)
                if pn is None or pn.is_inequality or pn.is_parenthesized:
                    continue

                is_var_risk = bool(re.match(r"^VaR\b", hdr))
                if (
                    not is_var_risk
                    and re.search(
                        r"^(?:std\.?|sd|st\.?\s*dev|variance|var|rmse|mae|mse|标准差|方差)$",
                        hdr,
                        re.IGNORECASE,
                    )
                    and pn.value < 0
                ):
                    findings.append(
                        Finding(
                            rule_id="MATH-005",
                            engine="math",
                            severity=Severity.CRITICAL,
                            title="Negative dispersion / error metric",
                            message=f"Column '{hdr}' has impossible negative value {pn.raw}.",
                            location=self._loc(table, src, row=r_idx, col=c_idx),
                            evidence={"column": hdr, "observed": pn.value},
                            suggestion=f"Dispersion/error metric '{hdr}' must be >= 0.",
                        )
                    )
                elif re.search(r"^(?:r2|r\^2|r²|adj\.?\s*r2|adj\.?\s*r²|决定系数)$", hdr, re.IGNORECASE):
                    upper = Decimal("100") if pn.is_percent else Decimal("1")
                    if pn.value > upper + Decimal("1e-9"):
                        findings.append(
                            Finding(
                                rule_id="MATH-005",
                                engine="math",
                                severity=Severity.CRITICAL,
                                title="R-squared exceeds 1",
                                message=f"Column '{hdr}' reports {pn.raw}, exceeding theoretical maximum {upper}.",
                                location=self._loc(table, src, row=r_idx, col=c_idx),
                                evidence={"column": hdr, "observed": pn.value, "max_allowed": upper},
                                suggestion=f"Check '{hdr}' value {pn.raw}; R² cannot exceed {upper}.",
                            )
                        )
                elif re.search(r"^(?:corr|correlation|pearson|spearman|相关系数)$", hdr, re.IGNORECASE) and abs(pn.value) > Decimal("1") + Decimal("1e-9"):
                    findings.append(
                        Finding(
                            rule_id="MATH-005",
                            engine="math",
                            severity=Severity.CRITICAL,
                            title="Correlation outside [-1, 1]",
                            message=f"Column '{hdr}' reports {pn.raw}, outside valid [-1, 1] bounds.",
                            location=self._loc(table, src, row=r_idx, col=c_idx),
                            evidence={"column": hdr, "observed": pn.value},
                            suggestion="Correlation coefficients must lie within [-1, 1].",
                        )
                    )
                elif PVAL_COL_RE.search(hdr) and (pn.value < 0 or pn.value > 1):
                    findings.append(
                        Finding(
                            rule_id="MATH-005",
                            engine="math",
                            severity=Severity.CRITICAL,
                            title="p-value outside [0, 1]",
                            message=f"Column '{hdr}' reports impossible p-value {pn.raw}.",
                            location=self._loc(table, src, row=r_idx, col=c_idx),
                            evidence={"column": hdr, "observed": pn.value},
                            suggestion="A valid p-value must lie within [0, 1].",
                        )
                    )
                elif re.search(r"^(?:accuracy|auc|roc[-_\s]?auc|prob|probability|precision|recall|f1|准确率|精确率|召回率)$", hdr, re.IGNORECASE):
                    upper = Decimal("100") if pn.is_percent or "%" in hdr else Decimal("1")
                    if pn.value < 0 or pn.value > upper + Decimal("1e-9"):
                        findings.append(
                            Finding(
                                rule_id="MATH-005",
                                engine="math",
                                severity=Severity.CRITICAL,
                                title="Bounded metric outside valid range",
                                message=f"Column '{hdr}' reports {pn.raw}, outside [0, {upper}].",
                                location=self._loc(table, src, row=r_idx, col=c_idx),
                                evidence={"column": hdr, "observed": pn.value, "bounds": [0, upper]},
                                suggestion=f"Check metric '{hdr}' ({pn.raw}) for unit or calculation errors.",
                            )
                        )

        # 2) Row-oriented regression summary check: Adjusted R² > R² across columns
        r2_row_idx: int | None = None
        adj_r2_row_idx: int | None = None
        for r_idx, row in enumerate(table.rows):
            lbl = row[0].text.strip().lower()
            if re.match(r"^(?:adj\.?|adjusted|调整后)\s*(?:r2|r\^2|r²)$", lbl):
                adj_r2_row_idx = r_idx
            elif re.match(r"^(?:r2|r\^2|r²|r-squared|决定系数)$", lbl):
                r2_row_idx = r_idx

        if r2_row_idx is not None and adj_r2_row_idx is not None:
            r2_row = table.rows[r2_row_idx]
            adj_row = table.rows[adj_r2_row_idx]
            for c_idx in range(1, min(len(r2_row), len(adj_row))):
                r2_pn = parse_cell_number(r2_row[c_idx].text)
                adj_pn = parse_cell_number(adj_row[c_idx].text)
                if r2_pn and adj_pn and adj_pn.value > r2_pn.value + Decimal("1e-9"):
                    findings.append(
                        Finding(
                            rule_id="MATH-005",
                            engine="math",
                            severity=Severity.CRITICAL,
                            title="Adjusted R² exceeds R²",
                            message=(
                                f"Column {c_idx + 1} reports Adjusted R²={adj_pn.raw} > R²={r2_pn.raw}, "
                                "which is mathematically impossible."
                            ),
                            location=self._loc(table, src, row=adj_r2_row_idx, col=c_idx),
                            evidence={"r2": r2_pn.value, "adj_r2": adj_pn.value},
                            suggestion="Verify R² and Adjusted R² rows; Adjusted R² must be <= R².",
                        )
                    )
        return findings

    def _check_decimal_precision(self, table: TableIR, src: str) -> list[Finding]:
        """MATH-006: Inconsistent decimal precision inside a numeric metric column."""
        findings: list[Finding] = []
        headers = table.flat_headers
        num_cols = max((len(r) for r in table.rows), default=0)

        for c_idx in range(1, num_cols):
            hdr = headers[c_idx] if c_idx < len(headers) else f"Col {c_idx + 1}"
            if COUNT_OR_ID_COL_RE.search(hdr.strip()):
                continue

            decs: list[int] = []
            samples: list[str] = []
            for row in table.rows:
                if _is_banner_row(row):
                    continue
                lbl = row[0].text.strip()
                # Skip summary footer rows like N / Observations / R² in regression tables
                if COUNT_OR_ID_COL_RE.search(lbl) or re.match(
                    r"^(?:obs|n|样本量|观测值|r2|r\^2|r²|adj\.?\s*r2|adjusted\s*r2|aic|bic|log[-_\s]?likelihood|f[-_\s]?stat|调整后r²|决定系数)",
                    lbl,
                    re.IGNORECASE,
                ):
                    continue
                cell = _cell_at(row, c_idx)
                if cell is None or cell.is_merged_continuation:
                    continue
                pn = parse_cell_number(cell.text)
                if pn is None or pn.is_inequality or pn.is_parenthesized:
                    continue
                decs.append(pn.decimals)
                samples.append(pn.raw)

            if len(decs) < 3:
                continue
            unique_decs = sorted(set(decs))
            # Flag if >=3 distinct decimal lengths or mixing integers with >=2-decimal floats
            if len(unique_decs) >= 3 or (0 in unique_decs and max(unique_decs) >= 2):
                findings.append(
                    Finding(
                        rule_id="MATH-006",
                        engine="math",
                        severity=Severity.INFO,
                        title="Inconsistent decimal precision in column",
                        message=(
                            f"Column '{hdr}' mixes decimal precisions {unique_decs} "
                            f"(e.g. {', '.join(samples[:4])})."
                        ),
                        location=self._loc(table, src, row=0, col=c_idx),
                        evidence={
                            "column": hdr,
                            "decimal_counts": unique_decs,
                            "samples": samples[:5],
                        },
                        suggestion=f"Standardize decimal places across column '{hdr}' for publication consistency.",
                    )
                )
        return findings

    def _check_regression_coef_se(self, table: TableIR, src: str) -> list[Finding]:
        """MATH-007: Regression coef / SE vs. t-stat / significance stars consistency."""
        findings: list[Finding] = []
        note = table.note or ""
        headers = table.flat_headers
        thresholds = _parse_star_thresholds(note)

        # Conservative small-df t-critical lower bounds to avoid false positives on small samples
        # Standard large-sample: 10% -> 1.645, 5% -> 1.96, 1% -> 2.576, 0.1% -> 3.291
        def min_t_for_threshold(p_thresh: Decimal) -> Decimal:
            if p_thresh <= Decimal("0.001"):
                return Decimal("2.80")
            if p_thresh <= Decimal("0.01"):
                return Decimal("2.20")
            if p_thresh <= Decimal("0.05"):
                return Decimal("1.70")
            return Decimal("1.30")

        # Mode A: Explicit columns Coef, SE, optional t-stat
        coef_c = next((i for i, h in enumerate(headers) if COEF_COL_RE.search(h)), None)
        se_c = next((i for i, h in enumerate(headers) if SE_COL_RE.search(h)), None)
        t_c = next((i for i, h in enumerate(headers) if TSTAT_COL_RE.search(h)), None)

        if coef_c is not None and se_c is not None:
            for r_idx, row in enumerate(table.rows):
                if _is_banner_row(row):
                    continue
                c_cell = _cell_at(row, coef_c)
                s_cell = _cell_at(row, se_c)
                if not (c_cell and s_cell):
                    continue
                c_pn = parse_cell_number(c_cell.text)
                s_pn = parse_cell_number(s_cell.text)
                if not (c_pn and s_pn) or s_pn.value <= 0:
                    continue
                t_calc = abs(c_pn.value / s_pn.value)

                if t_c is not None:
                    t_cell = _cell_at(row, t_c)
                    t_pn = parse_cell_number(t_cell.text) if t_cell else None
                    if t_pn is not None and abs(t_calc - abs(t_pn.value)) > Decimal("0.15"):
                        findings.append(
                            Finding(
                                rule_id="MATH-007",
                                engine="math",
                                severity=Severity.CRITICAL,
                                title="Regression coef / SE contradicts reported t-statistic",
                                message=(
                                    f"Row '{row[0].text.strip()}': |{c_pn.value} / {s_pn.value}| = {t_calc:.2f}, "
                                    f"but reported t-stat is {t_pn.raw}."
                                ),
                                location=self._loc(table, src, row=r_idx, col=t_c),
                                evidence={
                                    "coef": c_pn.value,
                                    "se": s_pn.value,
                                    "computed_abs_t": round(t_calc, 3),
                                    "reported_t": t_pn.value,
                                },
                                suggestion=f"Verify coef, SE, and t-stat for '{row[0].text.strip()}'.",
                            )
                        )

                if c_pn.stars > 0 and c_pn.stars in thresholds:
                    req_t = min_t_for_threshold(thresholds[c_pn.stars])
                    if t_calc < req_t:
                        findings.append(
                            Finding(
                                rule_id="MATH-007",
                                engine="math",
                                severity=Severity.CRITICAL,
                                title="Regression significance stars contradict coef / SE",
                                message=(
                                    f"Row '{row[0].text.strip()}' marks {c_pn.raw} ({c_pn.stars} star(s)), "
                                    f"but |coef / SE| = {t_calc:.2f} is far below threshold (~{req_t})."
                                ),
                                location=self._loc(table, src, row=r_idx, col=coef_c),
                                evidence={
                                    "coef": c_pn.value,
                                    "se": s_pn.value,
                                    "computed_abs_t": round(t_calc, 3),
                                    "stars": c_pn.stars,
                                },
                                suggestion=f"Check SE or significance stars for '{row[0].text.strip()}'.",
                            )
                        )
            return findings

        # Mode B: Stacked regression table (coef row followed by parenthesized SE row)
        # Skip if table note states parentheses hold t-stats or p-values!
        if PAREN_IS_T_OR_P_RE.search(note):
            return findings

        for r_idx in range(len(table.rows) - 1):
            coef_row = table.rows[r_idx]
            se_row = table.rows[r_idx + 1]
            if _is_banner_row(coef_row):
                continue
            se_label = se_row[0].text.strip()
            if se_label and not SE_COL_RE.search(se_label):
                continue

            for c_idx in range(1, min(len(coef_row), len(se_row))):
                c_pn = parse_cell_number(coef_row[c_idx].text)
                s_pn = parse_cell_number(se_row[c_idx].text)
                if not (c_pn and s_pn) or not s_pn.is_parenthesized:
                    continue
                # Parenthesized SE must be strictly positive; negative parenthesized value is t-stat
                if s_pn.value <= 0:
                    continue
                if c_pn.stars == 0:
                    continue
                t_calc = abs(c_pn.value / s_pn.value)
                req_t = min_t_for_threshold(thresholds.get(c_pn.stars, Decimal("0.05")))
                if t_calc < req_t:
                    findings.append(
                        Finding(
                            rule_id="MATH-007",
                            engine="math",
                            severity=Severity.CRITICAL,
                            title="Stacked regression stars contradict coef / (SE)",
                            message=(
                                f"Variable '{coef_row[0].text.strip()}' (col {c_idx + 1}) shows {c_pn.raw} "
                                f"with SE {s_pn.raw}, yielding |t|={t_calc:.2f} which contradicts {c_pn.stars} star(s)."
                            ),
                            location=self._loc(table, src, row=r_idx, col=c_idx),
                            evidence={
                                "variable": coef_row[0].text.strip(),
                                "coef": c_pn.value,
                                "se": s_pn.value,
                                "computed_abs_t": round(t_calc, 3),
                                "stars": c_pn.stars,
                            },
                            suggestion="Verify whether parentheses contain SE or t-stat, or correct the significance stars.",
                        )
                    )
        return findings

    def _check_confidence_intervals(self, ctx: AuditContext) -> list[Finding]:
        """MATH-008: Inverted confidence interval bounds or point estimate outside CI."""
        doc = ctx.document
        src = doc.source_path
        findings: list[Finding] = []

        ci_bounds_re = re.compile(
            r"(?:9[059]%\s*)?(?:CI|confidence\s+interval|credible\s+interval|置信区间)\s*[:：=]?\s*"
            r"[\[\(（]\s*(?P<lo>[+\-]?\d+(?:\.\d+)?)\s*(?:,|;|to)\s*(?P<hi>[+\-]?\d+(?:\.\d+)?)\s*[\]\)）]",
            re.IGNORECASE,
        )
        est_ci_prose_re = re.compile(
            r"(?P<est>[+\-]?\d+(?:\.\d+)?)\s*%?\s*\(\s*(?:9[059]%\s*)?(?:CI|置信区间)\s*[:：=]?\s*"
            r"[\[\(（]?\s*(?P<lo>[+\-]?\d+(?:\.\d+)?)\s*(?:,|;|to)\s*(?P<hi>[+\-]?\d+(?:\.\d+)?)\s*[\]\)）]?\s*\)",
            re.IGNORECASE,
        )
        est_ci_cell_re = re.compile(
            r"^(?P<est>[+\-]?\d+(?:\.\d+)?)\s*%?\s*\[\s*(?P<lo>[+\-]?\d+(?:\.\d+)?)\s*(?:,|;|\s+to\s+)\s*(?P<hi>[+\-]?\d+(?:\.\d+)?)\s*%?\s*\]$",
            re.IGNORECASE,
        )

        def _check_pair(
            lo_s: str,
            hi_s: str,
            est_s: str | None,
            loc: Location,
            quoted: str,
        ) -> None:
            lo = Decimal(lo_s)
            hi = Decimal(hi_s)
            if lo > hi:
                findings.append(
                    Finding(
                        rule_id="MATH-008",
                        engine="math",
                        severity=Severity.CRITICAL,
                        title="Inverted confidence interval bounds",
                        message=f"Confidence interval [{lo}, {hi}] has lower bound > upper bound.",
                        location=loc,
                        evidence={"lower": lo, "upper": hi, "quoted_text": quoted[:140]},
                        suggestion=f"Check the ordering of CI bounds ([{hi}, {lo}]).",
                    )
                )
                return
            if est_s is not None:
                est = Decimal(est_s)
                if est < lo - Decimal("1e-9") or est > hi + Decimal("1e-9"):
                    findings.append(
                        Finding(
                            rule_id="MATH-008",
                            engine="math",
                            severity=Severity.CRITICAL,
                            title="Point estimate outside confidence interval",
                            message=f"Point estimate {est} lies outside its reported interval [{lo}, {hi}].",
                            location=loc,
                            evidence={"estimate": est, "lower": lo, "upper": hi, "quoted_text": quoted[:140]},
                            suggestion=f"Verify estimate {est} and interval [{lo}, {hi}].",
                        )
                    )

        for p in doc.paragraphs:
            if p.is_code_block or not p.text.strip():
                continue
            norm = normalize_minus(p.text)
            loc = Location(
                source_file=src,
                paragraph_index=p.index,
                section=" > ".join(p.section_path) if p.section_path else None,
            )
            matched_spans: list[tuple[int, int]] = []
            for m in est_ci_prose_re.finditer(norm):
                matched_spans.append((m.start(), m.end()))
                _check_pair(m.group("lo"), m.group("hi"), m.group("est"), loc, p.text)
            for m in ci_bounds_re.finditer(norm):
                if any(s <= m.start() and m.end() <= e for s, e in matched_spans):
                    continue
                _check_pair(m.group("lo"), m.group("hi"), None, loc, p.text)

        for tbl in doc.tables:
            for r_idx, row in enumerate(tbl.rows):
                for c_idx, cell in enumerate(row):
                    norm = normalize_minus(cell.text.strip())
                    if not norm:
                        continue
                    loc = self._loc(tbl, src, row=r_idx, col=c_idx)
                    m_cell = est_ci_cell_re.match(norm)
                    if m_cell:
                        _check_pair(m_cell.group("lo"), m_cell.group("hi"), m_cell.group("est"), loc, cell.text.strip())
                    else:
                        for m in ci_bounds_re.finditer(norm):
                            _check_pair(m.group("lo"), m.group("hi"), None, loc, cell.text.strip())

        return findings
