"""Engine 2: Prose <-> Table <-> External Data three-way reconciliation (RECON-001 .. RECON-007)."""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from typing import Literal

from reviewer0.engines.base import AuditContext
from reviewer0.extractors.numbers import (
    UNIT_MULTIPLIERS,
    NumericClaim,
    ParsedNumber,
    extract_numeric_claims,
    normalize_minus,
    parse_cell_number,
)
from reviewer0.models import (
    CellIR,
    ColumnStats,
    DataSourceIR,
    Finding,
    Location,
    ParagraphIR,
    Severity,
    TableIR,
)

# Sentence splitting (preserves common abbreviations like Fig., Tab., et al., e.g.)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?])\s*|(?<!\bFig)(?<!\bTab)(?<!\bEq)(?<!\bSec)(?<!\bNo)(?<!\bDr)(?<!\bMr)(?<!\bal)(?<!\be\.g)(?<!\bi\.e)\.\s+|\n+")

# Explicit table references inside prose
TABLE_REF_RE = re.compile(
    r"(?:\b(?:Table|Tab\.)\s*(?P<en>[A-Z]?\d+(?:\.\d+)?)\b)|(?:表\s*(?P<zh>[A-Z]?\d+(?:[-.]\d+)?))",
    re.IGNORECASE,
)
ABOVE_TABLE_REF_RE = re.compile(
    r"(?:the\s+table\s+above|above\s+table|as\s+shown\s+above|如上表|上表显示|由上表|表中显示)",
    re.IGNORECASE,
)

# Directional cues for RECON-002
POS_DIR_RE = re.compile(
    r"(?:\b(?:increased?|rose|rise|grew|grow|jumped|surged|expanded|improved|gained|higher|up\s+by|growth\s+of|rose\s+by)\b|"
    r"(?:上升|增长|上涨|提高|高于|增加|扩大|回升|上行|提升|正增长))",
    re.IGNORECASE,
)
NEG_DIR_RE = re.compile(
    r"(?:\b(?:decreased?|fell|fall|declined?|dropped?|shrank|contracted|worsened|lost|lower|down\s+by|decline\s+of|fell\s+by)\b|"
    r"(?:下降|降低|下跌|减少|低于|收缩|回落|下行|下滑|萎缩|负增长))",
    re.IGNORECASE,
)
NEGATION_GUARD_RE = re.compile(
    r"(?:\b(?:not|never|no|didn't|did\s+not|does\s+not|fail(?:ed)?\s+to)\b|(?:未|没有|并未|并非|不再|不))",
    re.IGNORECASE,
)

# Sample size extraction for RECON-004
SAMPLE_SIZE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"(?<![A-Za-z])(?:N|n)\s*=\s*(?P<num>\d{1,3}(?:,\d{3})+|\d{2,7})\b(?P<tail>[^,.;，。；\n]{0,25})",
    ),
    re.compile(
        r"(?:sample\s+size\s+(?:of|is|=)|total\s+of|sample\s+of|consists?\s+of)\s+(?P<num>\d{1,3}(?:,\d{3})+|\d{2,7})\s*"
        r"(?P<tail>observations?|obs\.?|trading\s+days?|days?|samples?|rows?|records?|firms?|companies|stocks?|patients?|participants?|subjects?|countries)?",
        re.IGNORECASE,
    ),
    re.compile(
        r"样本量(?:为|共有|共)?\s*(?P<num>\d{1,3}(?:,\d{3})+|\d{2,7})\s*"
        r"(?P<tail>个?交易日|个?观测值?|个?样本|条记录|家公司|家企业|只股票|名受试者|名患者|例)?",
    ),
    re.compile(
        r"共(?:包含|纳入|有)?\s*(?P<num>\d{1,3}(?:,\d{3})+|\d{2,7})\s*"
        r"(?P<tail>个?交易日|个?观测值?|个?样本|条记录|家公司|家企业|只股票|名受试者|名患者|例)",
    ),
]
SCOPE_TRAIN_RE = re.compile(r"(?:train(?:ing)?|in-?sample|训练集|样本内)", re.IGNORECASE)
SCOPE_TEST_RE = re.compile(r"(?:test(?:ing)?|out-?of-?sample|holdout|测试集|样本外)", re.IGNORECASE)
SCOPE_VAL_RE = re.compile(r"(?:validat(?:ion|ing)|\bval\b|验证集)", re.IGNORECASE)
SCOPE_SUB_RE = re.compile(r"(?:sub-?sample|subset|panel\s+[a-z]|group\s+[a-z0-9]|子样本|分组|控制组|实验组|对照组|处理组)", re.IGNORECASE)
ENTITY_UNIT_RE = re.compile(r"(?:firms?|companies|stocks?|patients?|participants?|subjects?|countries|公司|企业|股票|受试者|患者|例)", re.IGNORECASE)

# Unit extraction from table headers/captions for RECON-007
HEADER_UNIT_RE = re.compile(
    r"[\(\[（【]\s*(?:US\$|USD|RMB|CNY|\$|¥|￥)?\s*(?P<unit>万亿|亿元|万元|亿|万|千|billion|million|thousand|bps|bp|%|％|pp|M|B|K|T)\s*[\)\]）】]"
    r"|(?:单位\s*[:：]\s*(?P<unit_zh>万亿|亿元|万元|亿|万|千|bps|bp|%|％|百分点))",
    re.IGNORECASE,
)

RATE_OR_PCT_HEADER_RE = re.compile(
    r"(?:%|％|pct|percent|rate|ratio|margin|return|yield|growth|yoy|qoq|share|weight|accuracy|precision|recall|f1|auc|r2|r²|率|占比|比重|增长|同比|环比)",
    re.IGNORECASE,
)
SIGNED_METRIC_HEADER_RE = re.compile(
    r"(?:change|diff|delta|yoy|qoq|mom|growth|return|profit|net|spread|alpha|coef|beta|变动|变化|增幅|增速|同比|环比|涨跌|收益|系数)",
    re.IGNORECASE,
)
STAT_COL_MAP: list[tuple[str, re.Pattern[str]]] = [
    ("mean", re.compile(r"^(?:mean|avg|average|均值|平均值)$", re.IGNORECASE)),
    ("std", re.compile(r"^(?:std\.?|sd|st\.?\s*dev|标准差)$", re.IGNORECASE)),
    ("min_val", re.compile(r"^(?:min|minimum|最小值)$", re.IGNORECASE)),
    ("median", re.compile(r"^(?:median|p50|中位数)$", re.IGNORECASE)),
    ("max_val", re.compile(r"^(?:max|maximum|最大值)$", re.IGNORECASE)),
    ("numeric_count", re.compile(r"^(?:n|obs|observations|count|样本量|观测值)$", re.IGNORECASE)),
]


def _norm_key(text: str) -> str:
    clean = re.sub(r"[\(\[（【][^\)\]）】]*[\)\]）】]", "", text)
    clean = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", "", clean).lower()
    return clean


# Contrastive / multi-metric clause boundaries for claim-to-label scoping
CLAUSE_BOUNDARY_RE = re.compile(
    r"(?:[;；]|,\s*(?:while|whereas)\b|\b(?:while|whereas)\b|，\s*(?:而|但|其中|同时))",
    re.IGNORECASE,
)


def _active_clause(sentence: str, claim_start: int, claim_end: int) -> tuple[str, int]:
    """Return (clause_text, local_claim_start) containing [claim_start, claim_end]."""
    c_start = 0
    c_end = len(sentence)
    for m in CLAUSE_BOUNDARY_RE.finditer(sentence):
        if m.end() <= claim_start:
            c_start = m.end()
        elif m.start() >= claim_end:
            c_end = m.start()
            break
    return sentence[c_start:c_end], claim_start - c_start


def _extract_tokens(text: str) -> set[str]:
    low = text.lower()
    tokens: set[str] = set()
    # ASCII word tokens (len >= 2)
    for w in re.findall(r"[a-z][a-z0-9_]+", low):
        if len(w) >= 2 and w not in {"the", "and", "for", "with", "from", "that", "this", "table", "tab", "was", "were", "are", "is", "by", "to", "of", "in", "on", "at"}:
            tokens.add(w)
    # Chinese character chunks (len >= 2)
    for zh in re.findall(r"[\u4e00-\u9fff]{2,}", low):
        tokens.add(zh)
    return tokens


def _canonical_unit_family(unit: str | None) -> tuple[str, Decimal] | None:
    if not unit:
        return None
    u = unit.strip().lower()
    if u in {"%", "％", "pct"}:
        return ("rate", Decimal("100"))  # 1% = 100 bps
    if u in {"bps", "bp"}:
        return ("rate", Decimal("1"))
    if u in UNIT_MULTIPLIERS:
        return ("scale", UNIT_MULTIPLIERS[u])
    return None


def _extract_header_unit(header: str, caption: str | None = None) -> str | None:
    for text in (header, caption or ""):
        m = HEADER_UNIT_RE.search(text)
        if m:
            return (m.group("unit") or m.group("unit_zh") or "").strip()
    return None


def _round_decimal(val: Decimal, decimals: int) -> tuple[Decimal, Decimal]:
    q = Decimal("10") ** (-decimals)
    return (
        val.quantize(q, rounding=ROUND_HALF_UP),
        val.quantize(q, rounding=ROUND_HALF_EVEN),
    )


CompareStatus = Literal["match", "rounding_slip", "scale_100x", "sign_flip", "mismatch"]


def _compare_numeric_values(
    obs_val: Decimal,
    obs_dec: int,
    obs_is_pct: bool,
    exp_val: Decimal,
    exp_dec: int,
    exp_is_pct: bool,
    *,
    col_is_rate_like: bool = False,
) -> tuple[CompareStatus, Decimal]:
    """Compare observed vs expected Decimal values with deterministic tolerance & slip classification."""
    # Case 1: Valid decimal-to-percent conversion (e.g. CSV stores 0.153, table/prose displays 15.3%)
    if obs_is_pct and not exp_is_pct and abs(exp_val) <= Decimal("1.5"):
        if _is_exact_or_valid_rounding(obs_val, obs_dec, exp_val * Decimal("100"), max(0, exp_dec - 2)):
            return ("match", exp_val * Decimal("100"))
        # Check if obs wrote 0.153% instead of 15.3% (100x slip!)
        if col_is_rate_like and exp_val != 0 and abs(obs_val - exp_val) <= _base_tol(obs_dec, exp_dec):
            return ("scale_100x", exp_val * Decimal("100"))
    if (
        exp_is_pct
        and not obs_is_pct
        and abs(obs_val) <= Decimal("1.5")
        and _is_exact_or_valid_rounding(obs_val * Decimal("100"), max(0, obs_dec - 2), exp_val, exp_dec)
    ):
        return ("match", exp_val)

    # Exact or valid coarser rounding match
    if _is_exact_or_valid_rounding(obs_val, obs_dec, exp_val, exp_dec):
        return ("match", exp_val)

    # Sign flip (same magnitude, opposite sign)
    if (
        obs_val != 0
        and exp_val != 0
        and (obs_val * exp_val < 0)
        and _is_exact_or_valid_rounding(abs(obs_val), obs_dec, abs(exp_val), exp_dec)
    ):
        return ("sign_flip", exp_val)

    # 100x percent scale slip (e.g., 0.15% vs 15.0%, or 1500% vs 15%)
    if obs_val != 0 and exp_val != 0 and (obs_is_pct or exp_is_pct or col_is_rate_like):
        if _is_exact_or_valid_rounding(obs_val * Decimal("100"), obs_dec, exp_val, exp_dec):
            return ("scale_100x", exp_val)
        if _is_exact_or_valid_rounding(obs_val / Decimal("100"), obs_dec + 2, exp_val, exp_dec):
            return ("scale_100x", exp_val)

    # Off-by-one rounding slip (RECON-006):
    # Happens when obs has strictly coarser precision than exp (e.g. 12.36 -> 12.3)
    if obs_dec < exp_dec:
        ulp = Decimal("10") ** (-obs_dec)
        r_up, r_even = _round_decimal(exp_val, obs_dec)
        if (abs(obs_val - r_up) == ulp or abs(obs_val - r_even) == ulp) and abs(obs_val - exp_val) <= ulp * Decimal("1.5"):
            return ("rounding_slip", r_up)

    # Also check valid rounding slip when exp was decimal ratio and obs is % (e.g. 0.1236 -> 12.3%)
    if obs_is_pct and not exp_is_pct and abs(exp_val) <= Decimal("1.5"):
        exp_scaled = exp_val * Decimal("100")
        exp_scaled_dec = max(0, exp_dec - 2)
        if obs_dec < exp_scaled_dec:
            ulp = Decimal("10") ** (-obs_dec)
            r_up, r_even = _round_decimal(exp_scaled, obs_dec)
            if (abs(obs_val - r_up) == ulp or abs(obs_val - r_even) == ulp) and abs(obs_val - exp_scaled) <= ulp * Decimal("1.5"):
                return ("rounding_slip", r_up)

    return ("mismatch", exp_val)


def _base_tol(obs_dec: int, exp_dec: int) -> Decimal:
    d = min(obs_dec, exp_dec)
    return Decimal("10") ** (-d) * Decimal("0.5") + Decimal("1e-9")


def _is_exact_or_valid_rounding(obs_val: Decimal, obs_dec: int, exp_val: Decimal, exp_dec: int) -> bool:
    if abs(obs_val - exp_val) <= Decimal("1e-9"):
        return True
    # Valid coarser rounding (e.g., 12.34 -> 12.3)
    if obs_dec < exp_dec:
        r_up, r_even = _round_decimal(exp_val, obs_dec)
        if obs_val in (r_up, r_even):
            return True
    # Reverse coarser rounding (e.g., table rounded to 12.3, prose quotes 12.34 from raw data)
    if exp_dec < obs_dec:
        r_up, r_even = _round_decimal(obs_val, exp_dec)
        if exp_val in (r_up, r_even):
            return True
    return False


class ReconcileEngine:
    name = "reconcile"

    def run(self, ctx: AuditContext) -> list[Finding]:
        findings: list[Finding] = []
        findings.extend(self._reconcile_prose_with_tables(ctx))
        findings.extend(self._reconcile_sample_sizes(ctx))
        findings.extend(self._reconcile_tables_with_data_sources(ctx))
        findings.extend(self._reconcile_abstract_with_body(ctx))
        return findings

    def _reconcile_abstract_with_body(self, ctx: AuditContext) -> list[Finding]:
        """RECON-008: Flag single-valued metric contradictions between Abstract/Summary and body."""
        doc = ctx.document
        src = doc.source_path
        abs_head_re = re.compile(r"^(?:abstract|executive\s+summary|summary|摘要|核心摘要|执行摘要)\b", re.IGNORECASE)
        ref_head_re = re.compile(r"^(?:references|bibliography|参考文献)\b", re.IGNORECASE)
        metric_claim_re = re.compile(
            r"\b(?P<metric_en>roc[-_\s]?auc|auc|rmse|mae|r2|r²|f1|accuracy|sharpe|revenue|net\s+income|gross\s+margin|net\s+margin)\b"
            r"\s*(?:=|is|was|of|at|reaches?|achieves?|equals?|to)?\s*"
            r"(?P<val_en>[+\-]?\d+(?:\.\d+)?)\s*(?P<pct_en>%)?(?!\s*[-–—~]\s*\d)"
            r"|(?P<metric_zh>准确率|夏普比率|营业收入|营收|净利润|毛利率|净利率)"
            r"\s*(?:为|达|达到|是|至|=)?\s*"
            r"(?P<val_zh>[+\-]?\d+(?:\.\d+)?)\s*(?P<pct_zh>%|％)?(?!\s*[-–—~至]\s*\d)",
            re.IGNORECASE,
        )

        canon_map = {
            "roc-auc": "auc", "roc_auc": "auc", "roc auc": "auc",
            "r²": "r2", "营业收入": "revenue", "营收": "revenue",
            "准确率": "accuracy", "夏普比率": "sharpe", "净利润": "net income",
            "毛利率": "gross margin", "净利率": "net margin",
        }

        abs_paras: list[ParagraphIR] = []
        body_paras: list[ParagraphIR] = []
        for p in doc.paragraphs:
            if p.is_code_block or p.heading_level is not None or not p.text.strip():
                continue
            sec_str = " ".join(p.section_path).lower()
            if any(ref_head_re.match(s.strip()) for s in p.section_path):
                continue
            if any(abs_head_re.match(s.strip()) for s in p.section_path) or re.match(
                r"^(?:abstract|摘要)\s*[:：.]", p.text.strip(), re.IGNORECASE
            ):
                abs_paras.append(p)
            elif "references" not in sec_str:
                body_paras.append(p)

        if not abs_paras or not body_paras:
            return []

        def _collect(paras: list[ParagraphIR]) -> dict[str, list[tuple[Decimal, int, bool, str, int, str]]]:
            buckets: dict[str, list[tuple[Decimal, int, bool, str, int, str]]] = defaultdict(list)
            for p in paras:
                norm = normalize_minus(p.text)
                for m in metric_claim_re.finditer(norm):
                    raw_m = (m.group("metric_en") or m.group("metric_zh") or "").lower().strip()
                    key = canon_map.get(raw_m, raw_m)
                    val_s = m.group("val_en") or m.group("val_zh") or ""
                    pct = bool(m.group("pct_en") or m.group("pct_zh"))
                    dec = len(val_s.split(".", 1)[1]) if "." in val_s else 0
                    disp = f"{val_s}%" if pct else val_s
                    buckets[key].append((Decimal(val_s), dec, pct, disp, p.index, p.text[:160]))
            return buckets

        abs_vals = _collect(abs_paras)
        body_vals = _collect(body_paras)
        findings: list[Finding] = []

        for key, a_items in abs_vals.items():
            b_items = body_vals.get(key)
            if not b_items:
                continue
            uniq_a = {(v, pct) for v, _, pct, _, _, _ in a_items}
            uniq_b = {(v, pct) for v, _, pct, _, _, _ in b_items}
            if len(uniq_a) != 1 or len(uniq_b) != 1:
                continue
            a_val, a_dec, a_pct, a_disp, a_pidx, a_quote = a_items[0]
            b_val, b_dec, b_pct, b_disp, _b_pidx, _b_quote = b_items[0]
            if a_pct != b_pct:
                continue
            status, _ = _compare_numeric_values(a_val, a_dec, a_pct, b_val, b_dec, b_pct)
            if status == "match":
                continue
            findings.append(
                Finding(
                    rule_id="RECON-008",
                    engine="reconcile",
                    severity=Severity.CRITICAL,
                    title="Abstract / summary metric conflicts with main body",
                    message=(
                        f"Abstract reports {key.upper()} = {a_disp} (P{a_pidx + 1}), "
                        f"but the main body reports {b_disp}."
                    ),
                    location=Location(source_file=src, paragraph_index=a_pidx),
                    evidence={
                        "metric": key,
                        "observed": a_disp,
                        "expected": b_disp,
                        "quoted_text": a_quote,
                    },
                    suggestion=f"Synchronize {key.upper()} between Abstract ({a_disp}) and main body ({b_disp}).",
                )
            )
        return findings

    def _reconcile_prose_with_tables(self, ctx: AuditContext) -> list[Finding]:
        """RECON-001, RECON-002, RECON-003, RECON-006, RECON-007: Prose <-> Table reconciliation."""
        doc = ctx.document
        if not doc.tables:
            return []

        findings: list[Finding] = []
        table_by_id: dict[str, TableIR] = {}
        for tbl in doc.tables:
            if tbl.table_id:
                table_by_id[tbl.table_id.strip().upper()] = tbl

        src = doc.source_path
        for para in doc.paragraphs:
            if para.is_code_block or para.heading_level is not None or not para.text.strip():
                continue
            # Skip table captions / notes themselves
            if any(t.caption and para.text.strip() == t.caption.strip() for t in doc.tables):
                continue

            sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(para.text) if s.strip()]
            for sent in sentences:
                target_tables = self._resolve_referenced_tables(sent, para, doc.tables, table_by_id)
                if not target_tables:
                    continue

                claims = extract_numeric_claims(sent)
                if not claims:
                    continue

                for claim in claims:
                    # Only inspect against the best-matching table if multiple tables referenced
                    match = self._match_claim_to_table_cell(claim, sent, target_tables)
                    if match is None:
                        continue
                    table, r_idx, c_idx, cell, cell_num, row_label, col_header = match

                    # 1) Check RECON-007: Unit / Magnitude Scale Slip
                    unit_finding = self._check_unit_scale_slip(
                        claim, table, r_idx, c_idx, cell_num, row_label, col_header, para, src
                    )
                    if unit_finding is not None:
                        findings.append(unit_finding)
                        continue

                    # Adjust claim value if prose validly converted units (e.g. 12500 万元 -> 1.25 亿元)
                    adj_claim_val = claim.value
                    adj_claim_is_pct = claim.is_percent
                    hdr_unit = _extract_header_unit(col_header, table.caption)
                    if hdr_unit and claim.unit:
                        f_hdr = _canonical_unit_family(hdr_unit)
                        f_clm = _canonical_unit_family(claim.unit)
                        if f_hdr and f_clm and f_hdr[0] == f_clm[0] and f_hdr[1] != f_clm[1]:
                            converted = claim.value * (f_clm[1] / f_hdr[1])
                            if _is_exact_or_valid_rounding(converted, claim.decimals, cell_num.value, cell_num.decimals):
                                continue

                    # 2) Check RECON-002: Directional verb vs. table sign reversal
                    clause_before = sent[max(0, claim.start - 45) : claim.start]
                    if NEGATION_GUARD_RE.search(clause_before) and (
                        POS_DIR_RE.search(clause_before) or NEG_DIR_RE.search(clause_before)
                    ):
                        continue

                    dir_finding = self._check_direction_reversal(
                        claim, sent, table, r_idx, c_idx, cell, cell_num, row_label, col_header, para, src
                    )
                    if dir_finding is not None:
                        findings.append(dir_finding)
                        continue

                    # Handle unsigned magnitude after negative directional verb (e.g. "fell by 5.2%" matching "-5.2%")
                    if (
                        adj_claim_val > 0
                        and cell_num.value < 0
                        and NEG_DIR_RE.search(clause_before)
                        and not NEGATION_GUARD_RE.search(clause_before)
                    ):
                        adj_claim_val = -adj_claim_val

                    col_is_rate = bool(RATE_OR_PCT_HEADER_RE.search(col_header))
                    status, expected_display = _compare_numeric_values(
                        adj_claim_val,
                        claim.decimals,
                        adj_claim_is_pct,
                        cell_num.value,
                        cell_num.decimals,
                        cell_num.is_percent,
                        col_is_rate_like=col_is_rate,
                    )

                    if status == "match":
                        continue

                    loc = Location(
                        source_file=src,
                        paragraph_index=para.index,
                        table_index=table.index,
                        row=r_idx,
                        col=c_idx,
                        section=" > ".join(para.section_path) if para.section_path else None,
                    )
                    t_name = f"Table {table.table_id}" if table.table_id else f"Table #{table.index + 1}"

                    if status == "sign_flip":
                        findings.append(
                            Finding(
                                rule_id="RECON-002",
                                engine="reconcile",
                                severity=Severity.CRITICAL,
                                title="Sign flip between prose and table",
                                message=(
                                    f"Prose reports {claim.raw} for '{row_label}' ({col_header}), "
                                    f"but {t_name} shows opposite sign {cell.text.strip()}."
                                ),
                                location=loc,
                                evidence={
                                    "quoted_text": sent[:180],
                                    "observed": claim.raw,
                                    "expected": cell.text.strip(),
                                    "table": t_name,
                                    "row_label": row_label,
                                    "column": col_header,
                                },
                                suggestion=f"Verify the sign of '{row_label}' ({col_header}) against {t_name} ({cell.text.strip()}).",
                            )
                        )
                    elif status == "scale_100x":
                        findings.append(
                            Finding(
                                rule_id="RECON-003",
                                engine="reconcile",
                                severity=Severity.CRITICAL,
                                title="100x percentage scale slip between prose and table",
                                message=(
                                    f"Prose reports {claim.raw} for '{row_label}' ({col_header}), "
                                    f"which is off by 100x compared to {t_name} ({cell.text.strip()})."
                                ),
                                location=loc,
                                evidence={
                                    "quoted_text": sent[:180],
                                    "observed": claim.raw,
                                    "expected": str(expected_display),
                                    "table_cell": cell.text.strip(),
                                    "table": t_name,
                                },
                                suggestion=f"Check decimal-vs-percentage conversion for '{row_label}' ({col_header}); {t_name} reports {cell.text.strip()}.",
                            )
                        )
                    elif status == "rounding_slip":
                        findings.append(
                            Finding(
                                rule_id="RECON-006",
                                engine="reconcile",
                                severity=Severity.WARNING,
                                title="Off-by-one rounding discrepancy between prose and table",
                                message=(
                                    f"Prose rounds '{row_label}' ({col_header}) to {claim.raw}, "
                                    f"but {t_name} reports {cell.text.strip()} (properly rounds to {expected_display})."
                                ),
                                location=loc,
                                evidence={
                                    "quoted_text": sent[:180],
                                    "observed": claim.raw,
                                    "expected_rounded": str(expected_display),
                                    "table_cell": cell.text.strip(),
                                    "table": t_name,
                                },
                                suggestion=f"Update rounded value in prose from {claim.raw} to {expected_display}.",
                            )
                        )
                    else:
                        findings.append(
                            Finding(
                                rule_id="RECON-001",
                                engine="reconcile",
                                severity=Severity.CRITICAL,
                                title="Prose number conflicts with referenced table",
                                message=(
                                    f"Prose reports {claim.raw} for '{row_label}' ({col_header}), "
                                    f"but {t_name} reports {cell.text.strip()}."
                                ),
                                location=loc,
                                evidence={
                                    "quoted_text": sent[:180],
                                    "observed": claim.raw,
                                    "expected": cell.text.strip(),
                                    "table": t_name,
                                    "row_label": row_label,
                                    "column": col_header,
                                },
                                suggestion=f"Reconcile prose value {claim.raw} with {t_name} cell ({row_label}, {col_header}) = {cell.text.strip()}.",
                            )
                        )

        return findings

    def _resolve_referenced_tables(
        self,
        sentence: str,
        para: ParagraphIR,
        all_tables: list[TableIR],
        table_by_id: dict[str, TableIR],
    ) -> list[TableIR]:
        matched: list[TableIR] = []
        for m in TABLE_REF_RE.finditer(sentence):
            tid = (m.group("en") or m.group("zh") or "").strip().upper()
            if tid in table_by_id and table_by_id[tid] not in matched:
                matched.append(table_by_id[tid])
        if matched:
            return matched

        if ABOVE_TABLE_REF_RE.search(sentence):
            preceding = [t for t in all_tables if (t.paragraph_index or 0) <= para.index]
            if preceding:
                return [preceding[-1]]
        return []

    def _match_claim_to_table_cell(
        self,
        claim: NumericClaim,
        sentence: str,
        tables: list[TableIR],
    ) -> tuple[TableIR, int, int, CellIR, ParsedNumber, str, str] | None:
        clause_text, local_claim_pos = _active_clause(sentence, claim.start, claim.end)
        sent_low = clause_text.lower()

        best_score = 0.0
        best_candidates: list[tuple[float, TableIR, int, int, CellIR, ParsedNumber, str, str]] = []

        for table in tables:
            headers = table.flat_headers
            # Guard: skip claim if its digits are literally embedded inside any row/column label (e.g. "300" in "沪深300")
            claim_embedded_in_label = False
            for r in table.rows:
                if r and self._claim_overlaps_label(claim, sentence, r[0].text.strip()):
                    claim_embedded_in_label = True
                    break
            if not claim_embedded_in_label:
                for hdr in headers:
                    if self._claim_overlaps_label(claim, sentence, hdr.strip()):
                        claim_embedded_in_label = True
                        break
            if claim_embedded_in_label:
                return None

            # Find candidate columns matching active clause context with distance weighting
            col_scores: dict[int, float] = {}
            numeric_cols: list[int] = []
            for c_idx in range(1, len(headers)):
                hdr = headers[c_idx].strip()
                if not hdr:
                    continue
                if any(
                    c_idx < len(r) and parse_cell_number(r[c_idx].text) is not None
                    for r in table.rows
                ):
                    numeric_cols.append(c_idx)
                s = self._label_match_score(hdr, sent_low, local_claim_pos)
                if s > 0:
                    col_scores[c_idx] = s

            # Find candidate rows matching active clause context with distance weighting
            row_scores: dict[int, float] = {}
            for r_idx, row in enumerate(table.rows):
                if not row:
                    continue
                lbl = row[0].text.strip()
                if not lbl:
                    continue
                s = self._label_match_score(lbl, sent_low, local_claim_pos)
                if s > 0:
                    row_scores[r_idx] = s

            # If only 1 numeric column exists, allow matching purely by row label
            if not col_scores and len(numeric_cols) == 1:
                col_scores[numeric_cols[0]] = 1.0
            # If only 1 data row exists, allow matching purely by column header
            if not row_scores and len(table.rows) == 1:
                row_scores[0] = 1.0

            for r_idx, r_score in row_scores.items():
                row = table.rows[r_idx]
                row_label = row[0].text.strip()
                for c_idx, c_score in col_scores.items():
                    if c_idx >= len(row):
                        continue
                    cell = row[c_idx]
                    if cell.is_merged_continuation:
                        continue
                    pn = parse_cell_number(cell.text)
                    if pn is None or pn.is_inequality or pn.is_parenthesized:
                        continue
                    total_score = r_score + c_score
                    if abs(claim.value - pn.value) <= Decimal("1e-9"):
                        total_score += 0.25
                    if total_score > best_score:
                        best_score = total_score
                    best_candidates.append(
                        (total_score, table, r_idx, c_idx, cell, pn, row_label, headers[c_idx])
                    )

        if not best_candidates or best_score < 2.0:
            return None

        top = [c for c in best_candidates if c[0] >= best_score - 0.05]
        # Require unambiguous single winner to protect precision
        if len(top) != 1:
            return None
        _, table, r_idx, c_idx, cell, pn, row_label, col_header = top[0]
        return (table, r_idx, c_idx, cell, pn, row_label, col_header)

    def _claim_overlaps_label(self, claim: NumericClaim, sentence: str, label: str) -> bool:
        clean_lbl = re.sub(r"[\(\[（【][^\)\]）】]*[\)\]）】]", "", label).strip()
        if not clean_lbl or not any(ch.isdigit() for ch in clean_lbl):
            return False
        s_low = sentence.lower()
        l_low = clean_lbl.lower()
        start = 0
        while True:
            pos = s_low.find(l_low, start)
            if pos == -1:
                return False
            if pos <= claim.start and claim.end <= pos + len(l_low):
                return True
            start = pos + 1

    def _label_match_score(self, label: str, full_sent: str, claim_pos: int) -> float:
        clean_lbl = re.sub(r"[\(\[（【][^\)\]）】]*[\)\]）】]", "", label).strip().lower()
        if not clean_lbl or len(clean_lbl) < 1:
            return 0.0

        # Direct match with distance-aware proximity bonus (strongly prefers label right before claim)
        if clean_lbl.isascii() and len(clean_lbl) <= 4:
            pat = re.compile(rf"(?<![a-z0-9]){re.escape(clean_lbl)}(?![a-z0-9])", re.IGNORECASE)
            matches = list(pat.finditer(full_sent))
        else:
            matches = list(re.finditer(re.escape(clean_lbl), full_sent))

        if matches:
            best = 0.0
            for m in matches:
                if m.end() <= claim_pos:
                    dist = claim_pos - m.end()
                    # Prefer immediate preceding subject ("Alpha is 12.3%") over earlier clause
                    score = 3.0 - min(dist, 80) * 0.02
                else:
                    dist = m.start() - claim_pos
                    score = 2.0 - min(dist, 80) * 0.02
                if score > best:
                    best = score
            return max(1.0, best)

        # Token overlap fallback with YoY/QoQ and academic/business synonym expansion
        lbl_tokens = _extract_tokens(clean_lbl)
        _synonyms: dict[str, set[str]] = {
            "yoy": {"year-over-year", "year over year", "同比"},
            "qoq": {"quarter-over-quarter", "quarter over quarter", "环比"},
            "sd": {"standard deviation", "std", "标准差"},
            "std": {"standard deviation", "sd", "标准差"},
            "acc": {"accuracy", "准确率"},
            "ll": {"log loss"},
            "rev": {"revenue", "营业收入", "营收"},
            "auc": {"roc-auc", "roc auc"},
        }
        expanded = set(lbl_tokens)
        for tok in lbl_tokens:
            if tok in _synonyms:
                expanded.update(_synonyms[tok])
        lbl_tokens = expanded
        if not lbl_tokens:
            return 0.0
        local_ctx = full_sent[max(0, claim_pos - 60) : min(len(full_sent), claim_pos + 35)]
        local_hits = sum(1 for tok in lbl_tokens if tok in local_ctx)
        if local_hits > 0:
            return 1.5 * (local_hits / len(lbl_tokens))
        sent_hits = sum(1 for tok in lbl_tokens if tok in full_sent)
        if sent_hits > 0:
            return 0.8 * (sent_hits / len(lbl_tokens))
        return 0.0

    def _check_unit_scale_slip(
        self,
        claim: NumericClaim,
        table: TableIR,
        r_idx: int,
        c_idx: int,
        cell_num: ParsedNumber,
        row_label: str,
        col_header: str,
        para: ParagraphIR,
        src: str,
    ) -> Finding | None:
        """RECON-007: Unit / magnitude scale mismatch (e.g. 万元 vs 亿元, bps vs %, M vs B)."""
        hdr_unit = _extract_header_unit(col_header, table.caption) or cell_num.unit
        if not hdr_unit or not claim.unit:
            return None

        fam_hdr = _canonical_unit_family(hdr_unit)
        fam_clm = _canonical_unit_family(claim.unit)
        if not fam_hdr or not fam_clm or fam_hdr[0] != fam_clm[0]:
            return None
        if fam_hdr[1] == fam_clm[1]:
            return None

        # If prose kept the raw number digits (or very close) despite changing the unit -> unit slip!
        if _is_exact_or_valid_rounding(abs(claim.value), claim.decimals, abs(cell_num.value), cell_num.decimals):
            t_name = f"Table {table.table_id}" if table.table_id else f"Table #{table.index + 1}"
            factor = fam_clm[1] / fam_hdr[1]
            return Finding(
                rule_id="RECON-007",
                engine="reconcile",
                severity=Severity.CRITICAL,
                title="Unit / magnitude scale slip between prose and table",
                message=(
                    f"Prose writes {claim.raw} (unit '{claim.unit}') for '{row_label}' ({col_header}), "
                    f"but {t_name} declares unit '{hdr_unit}' with value {cell_num.raw} (scale factor {factor:g}x)."
                ),
                location=Location(
                    source_file=src,
                    paragraph_index=para.index,
                    table_index=table.index,
                    row=r_idx,
                    col=c_idx,
                    section=" > ".join(para.section_path) if para.section_path else None,
                ),
                evidence={
                    "quoted_text": claim.sentence[:180],
                    "prose_value": claim.raw,
                    "prose_unit": claim.unit,
                    "table_value": cell_num.raw,
                    "table_unit": hdr_unit,
                    "scale_ratio": str(factor),
                },
                suggestion=f"Correct unit in prose to '{hdr_unit}' or convert the numeric value accordingly.",
            )
        return None

    def _check_direction_reversal(
        self,
        claim: NumericClaim,
        sentence: str,
        table: TableIR,
        r_idx: int,
        c_idx: int,
        cell: CellIR,
        cell_num: ParsedNumber,
        row_label: str,
        col_header: str,
        para: ParagraphIR,
        src: str,
    ) -> Finding | None:
        """RECON-002: Directional verb (increased/rose vs decreased/fell) contradicts table sign."""
        clause_before = sentence[max(0, claim.start - 45) : claim.start]
        if NEGATION_GUARD_RE.search(clause_before):
            return None

        pos_matches = list(POS_DIR_RE.finditer(clause_before))
        neg_matches = list(NEG_DIR_RE.finditer(clause_before))
        if not pos_matches and not neg_matches:
            return None

        # Pick whichever directional verb appears closest to the numeric claim
        last_pos = pos_matches[-1].end() if pos_matches else -1
        last_neg = neg_matches[-1].end() if neg_matches else -1

        t_name = f"Table {table.table_id}" if table.table_id else f"Table #{table.index + 1}"
        loc = Location(
            source_file=src,
            paragraph_index=para.index,
            table_index=table.index,
            row=r_idx,
            col=c_idx,
            section=" > ".join(para.section_path) if para.section_path else None,
        )

        # Positive verb + negative table value (with matching magnitude)
        if (
            last_pos > last_neg
            and cell_num.value < 0
            and _is_exact_or_valid_rounding(abs(claim.value), claim.decimals, abs(cell_num.value), cell_num.decimals)
        ):
            return Finding(
                rule_id="RECON-002",
                engine="reconcile",
                severity=Severity.CRITICAL,
                title="Direction reversal between prose verb and negative table value",
                message=(
                    f"Prose describes '{row_label}' ({col_header}) with an upward verb ('{pos_matches[-1].group(0)}') "
                    f"and value {claim.raw}, but {t_name} reports a negative value ({cell.text.strip()})."
                ),
                location=loc,
                evidence={
                    "quoted_text": sentence[:180],
                    "direction_word": pos_matches[-1].group(0),
                    "observed": claim.raw,
                    "table_cell": cell.text.strip(),
                },
                suggestion=f"Check whether '{row_label}' actually decreased ({cell.text.strip()}) or fix the table sign.",
            )

        # Negative verb + positive table value in a signed metric column (or explicit '+' in table)
        is_signed_col = bool(SIGNED_METRIC_HEADER_RE.search(col_header)) or cell.text.strip().startswith("+")
        if (
            last_neg > last_pos
            and cell_num.value > 0
            and is_signed_col
            and _is_exact_or_valid_rounding(abs(claim.value), claim.decimals, abs(cell_num.value), cell_num.decimals)
        ):
            return Finding(
                rule_id="RECON-002",
                engine="reconcile",
                severity=Severity.CRITICAL,
                title="Direction reversal between prose verb and positive table value",
                message=(
                    f"Prose describes '{row_label}' ({col_header}) with a downward verb ('{neg_matches[-1].group(0)}') "
                    f"and value {claim.raw}, but {t_name} reports a positive value ({cell.text.strip()})."
                ),
                location=loc,
                evidence={
                    "quoted_text": sentence[:180],
                    "direction_word": neg_matches[-1].group(0),
                    "observed": claim.raw,
                    "table_cell": cell.text.strip(),
                },
                suggestion=f"Check whether '{row_label}' actually increased ({cell.text.strip()}) or fix the table sign.",
            )
        return None

    def _reconcile_sample_sizes(self, ctx: AuditContext) -> list[Finding]:
        """RECON-004: Sample size (N) contradictions within matching scope/unit buckets."""
        doc = ctx.document
        src = doc.source_path
        # Bucket key: (scope, unit_class) -> list of (value_int, paragraph_index, snippet)
        buckets: dict[tuple[str, str], list[tuple[int, int, str]]] = defaultdict(list)

        for para in doc.paragraphs:
            if para.is_code_block or not para.text.strip():
                continue
            text = normalize_minus(para.text)
            for pattern in SAMPLE_SIZE_PATTERNS:
                for m in pattern.finditer(text):
                    num_s = m.group("num").replace(",", "")
                    if not num_s.isdigit():
                        continue
                    n_val = int(num_s)
                    # Ignore implausibly tiny counts or years
                    if n_val < 10 or (1900 <= n_val <= 2035 and "年" in text[m.end() : m.end() + 4]):
                        continue

                    ctx_win = text[max(0, m.start() - 40) : min(len(text), m.end() + 40)]
                    tail = m.group("tail") or ""

                    if SCOPE_TRAIN_RE.search(ctx_win):
                        scope = "train"
                    elif SCOPE_TEST_RE.search(ctx_win):
                        scope = "test"
                    elif SCOPE_VAL_RE.search(ctx_win):
                        scope = "val"
                    elif SCOPE_SUB_RE.search(ctx_win):
                        scope = "sub"
                    else:
                        scope = "total"

                    unit_cls = "entity" if ENTITY_UNIT_RE.search(tail + " " + ctx_win) else "obs"
                    buckets[(scope, unit_cls)].append((n_val, para.index, text[max(0, m.start() - 20) : min(len(text), m.end() + 25)].strip()))

        findings: list[Finding] = []
        for (scope, unit_cls), mentions in buckets.items():
            # Never flag subsample bucket because multiple distinct subsamples naturally have different sizes
            if scope == "sub":
                continue
            distinct_vals = sorted({v for v, _, _ in mentions})
            if len(distinct_vals) >= 2:
                first_v, first_p, first_snip = mentions[0]
                conflict = next((v, p, s) for v, p, s in mentions[1:] if v != first_v)
                findings.append(
                    Finding(
                        rule_id="RECON-004",
                        engine="reconcile",
                        severity=Severity.CRITICAL,
                        title=f"Contradictory {scope} sample size (N)",
                        message=(
                            f"Document reports conflicting '{scope}' {unit_cls} sample sizes: "
                            f"{first_v} (P{first_p + 1}) vs. {conflict[0]} (P{conflict[1] + 1})."
                        ),
                        location=Location(source_file=src, paragraph_index=conflict[1]),
                        evidence={
                            "scope": scope,
                            "unit_class": unit_cls,
                            "values": distinct_vals,
                            "first_mention": f"P{first_p + 1}: {first_snip}",
                            "conflicting_mention": f"P{conflict[1] + 1}: {conflict[2]}",
                        },
                        suggestion=f"Verify and unify all '{scope}' sample size mentions ({', '.join(map(str, distinct_vals))}).",
                    )
                )

        # Also compare single total obs N against raw-observation CSV row counts (skip small summary tables)
        total_obs = buckets.get(("total", "obs"), [])
        if total_obs:
            doc_n_vals = {v for v, _, _ in total_obs}
            if len(doc_n_vals) == 1:
                doc_n = next(iter(doc_n_vals))
                first_p = total_obs[0][1]
                for ds in ctx.data_sources:
                    row_cnt = len(ds.rows)
                    if row_cnt < 20:
                        continue
                    # Skip if CSV appears to be a metric summary table aligned to a document table
                    if any(self._find_table_data_alignment(t, ds) is not None for t in doc.tables):
                        continue
                    if row_cnt != doc_n:
                        findings.append(
                            Finding(
                                rule_id="RECON-004",
                                engine="reconcile",
                                severity=Severity.CRITICAL,
                                title="Document sample size (N) conflicts with source dataset row count",
                                message=(
                                    f"Document states total sample size N={doc_n} (P{first_p + 1}), "
                                    f"but attached data file '{ds.source_path}' contains {row_cnt} rows."
                                ),
                                location=Location(source_file=src, paragraph_index=first_p),
                                evidence={
                                    "document_n": doc_n,
                                    "dataset_rows": row_cnt,
                                    "data_source": ds.source_path,
                                },
                                suggestion=f"Confirm whether rows were filtered or update N={doc_n} to match {row_cnt} rows.",
                            )
                        )
        return findings

    def _reconcile_tables_with_data_sources(self, ctx: AuditContext) -> list[Finding]:
        """RECON-005 (+ RECON-002/003/006): Document tables <-> External CSV/XLSX/JSON."""
        doc = ctx.document
        if not doc.tables or not ctx.data_sources:
            return []

        findings: list[Finding] = []
        src = doc.source_path

        for table in doc.tables:
            for ds in ctx.data_sources:
                # Mode A: Direct row-key + header alignment
                alignment = self._find_table_data_alignment(table, ds)
                if alignment is not None:
                    findings.extend(self._diff_aligned_table(table, ds, alignment, src))
                    continue

                # Mode B: Descriptive statistics table vs raw dataset column statistics
                findings.extend(self._diff_descriptive_stats_table(table, ds, src))

        return findings

    def _find_table_data_alignment(
        self,
        table: TableIR,
        ds: DataSourceIR,
    ) -> tuple[str, dict[int, str], list[tuple[int, dict[str, str]]]] | None:
        if not table.rows or not ds.rows or not ds.headers:
            return None

        headers = table.flat_headers
        if len(headers) < 2:
            return None

        ds_hdr_norm = {_norm_key(h): h for h in ds.headers if _norm_key(h)}

        # Map document columns (c >= 1) to data source headers
        col_map: dict[int, str] = {}
        for c_idx in range(1, len(headers)):
            nk = _norm_key(headers[c_idx])
            if nk in ds_hdr_norm:
                col_map[c_idx] = ds_hdr_norm[nk]
        if not col_map:
            return None

        # Find key column in ds matching table col 0
        key_col_norm = _norm_key(headers[0])
        candidate_key_cols = [ds_hdr_norm[key_col_norm]] if key_col_norm in ds_hdr_norm else [ds.headers[0]]

        for key_col in candidate_key_cols:
            ds_by_key = {_norm_key(r.get(key_col, "")): r for r in ds.rows if _norm_key(r.get(key_col, ""))}
            matched_rows: list[tuple[int, dict[str, str]]] = []
            for r_idx, row in enumerate(table.rows):
                if not row:
                    continue
                rk = _norm_key(row[0].text)
                if rk and rk in ds_by_key:
                    matched_rows.append((r_idx, ds_by_key[rk]))
            min_required = 1 if len(table.rows) <= 2 else 2
            if len(matched_rows) >= min_required:
                return (key_col, col_map, matched_rows)
        return None

    def _diff_aligned_table(
        self,
        table: TableIR,
        ds: DataSourceIR,
        alignment: tuple[str, dict[int, str], list[tuple[int, dict[str, str]]]],
        src: str,
    ) -> list[Finding]:
        _, col_map, matched_rows = alignment
        headers = table.flat_headers
        findings: list[Finding] = []
        t_name = f"Table {table.table_id}" if table.table_id else f"Table #{table.index + 1}"
        ds_label = f"{ds.source_path} [{ds.sheet_name}]" if ds.sheet_name else ds.source_path

        for r_idx, ds_row in matched_rows:
            row = table.rows[r_idx]
            row_label = row[0].text.strip()
            for c_idx, ds_col in col_map.items():
                if c_idx >= len(row):
                    continue
                cell = row[c_idx]
                if cell.is_merged_continuation:
                    continue
                t_num = parse_cell_number(cell.text)
                d_raw = ds_row.get(ds_col, "")
                d_num = parse_cell_number(d_raw)
                if t_num is None or d_num is None or t_num.is_inequality or d_num.is_inequality:
                    continue

                col_is_rate = bool(RATE_OR_PCT_HEADER_RE.search(headers[c_idx]) or RATE_OR_PCT_HEADER_RE.search(ds_col))
                status, exp_val = _compare_numeric_values(
                    t_num.value,
                    t_num.decimals,
                    t_num.is_percent,
                    d_num.value,
                    d_num.decimals,
                    d_num.is_percent,
                    col_is_rate_like=col_is_rate,
                )
                if status == "match":
                    continue

                loc = Location(
                    source_file=src,
                    paragraph_index=table.paragraph_index,
                    table_index=table.index,
                    row=r_idx,
                    col=c_idx,
                    section=" > ".join(table.section_path) if table.section_path else None,
                )
                if status == "scale_100x":
                    findings.append(
                        Finding(
                            rule_id="RECON-003",
                            engine="reconcile",
                            severity=Severity.CRITICAL,
                            title="100x percentage scale slip vs. source data",
                            message=(
                                f"{t_name} cell ({row_label}, {headers[c_idx]}) = {cell.text.strip()} "
                                f"is off by 100x from source '{ds_label}' ({d_raw})."
                            ),
                            location=loc,
                            evidence={
                                "table": t_name,
                                "row_label": row_label,
                                "column": headers[c_idx],
                                "observed": cell.text.strip(),
                                "source_value": d_raw,
                                "expected": str(exp_val),
                                "data_source": ds_label,
                            },
                            suggestion=f"Fix 100x percentage scaling in {t_name} ({row_label}, {headers[c_idx]}).",
                        )
                    )
                elif status == "rounding_slip":
                    findings.append(
                        Finding(
                            rule_id="RECON-006",
                            engine="reconcile",
                            severity=Severity.WARNING,
                            title="Off-by-one rounding discrepancy vs. source data",
                            message=(
                                f"{t_name} cell ({row_label}, {headers[c_idx]}) = {cell.text.strip()}, "
                                f"but source '{ds_label}' value {d_raw} properly rounds to {exp_val}."
                            ),
                            location=loc,
                            evidence={
                                "table": t_name,
                                "row_label": row_label,
                                "column": headers[c_idx],
                                "observed": cell.text.strip(),
                                "source_value": d_raw,
                                "expected_rounded": str(exp_val),
                                "data_source": ds_label,
                            },
                            suggestion=f"Update rounded cell value from {cell.text.strip()} to {exp_val}.",
                        )
                    )
                elif status == "sign_flip":
                    findings.append(
                        Finding(
                            rule_id="RECON-002",
                            engine="reconcile",
                            severity=Severity.CRITICAL,
                            title="Sign flip between document table and source data",
                            message=(
                                f"{t_name} cell ({row_label}, {headers[c_idx]}) = {cell.text.strip()} "
                                f"has opposite sign from source '{ds_label}' ({d_raw})."
                            ),
                            location=loc,
                            evidence={
                                "table": t_name,
                                "row_label": row_label,
                                "column": headers[c_idx],
                                "observed": cell.text.strip(),
                                "source_value": d_raw,
                                "data_source": ds_label,
                            },
                            suggestion=f"Fix the sign of ({row_label}, {headers[c_idx]}) to match source ({d_raw}).",
                        )
                    )
                else:
                    findings.append(
                        Finding(
                            rule_id="RECON-005",
                            engine="reconcile",
                            severity=Severity.CRITICAL,
                            title="Document table value conflicts with external source data",
                            message=(
                                f"{t_name} cell ({row_label}, {headers[c_idx]}) reports {cell.text.strip()}, "
                                f"but source '{ds_label}' reports {d_raw}."
                            ),
                            location=loc,
                            evidence={
                                "table": t_name,
                                "row_label": row_label,
                                "column": headers[c_idx],
                                "observed": cell.text.strip(),
                                "source_value": d_raw,
                                "data_source": ds_label,
                            },
                            suggestion=f"Update {t_name} ({row_label}, {headers[c_idx]}) to match source value {d_raw}.",
                        )
                    )
        return findings

    def _diff_descriptive_stats_table(
        self,
        table: TableIR,
        ds: DataSourceIR,
        src: str,
    ) -> list[Finding]:
        """Verify descriptive statistics tables (Mean/SD/Min/Median/Max/N) against raw CSV columns."""
        headers = table.flat_headers
        stat_cols: dict[int, str] = {}
        for c_idx in range(1, len(headers)):
            hdr = headers[c_idx].strip()
            for attr_name, pat in STAT_COL_MAP:
                if pat.search(hdr):
                    stat_cols[c_idx] = attr_name
                    break
        if len(stat_cols) < 2:
            return []

        ds_stats_by_norm: dict[str, ColumnStats] = {
            _norm_key(col_name): st
            for col_name, st in ds.numeric_columns.items()
            if st.numeric_count >= 2 and _norm_key(col_name)
        }
        if not ds_stats_by_norm:
            return []

        findings: list[Finding] = []
        t_name = f"Table {table.table_id}" if table.table_id else f"Table #{table.index + 1}"
        ds_label = f"{ds.source_path} [{ds.sheet_name}]" if ds.sheet_name else ds.source_path

        for r_idx, row in enumerate(table.rows):
            if not row:
                continue
            rk = _norm_key(row[0].text)
            if rk not in ds_stats_by_norm:
                continue
            col_stats = ds_stats_by_norm[rk]
            row_label = row[0].text.strip()

            for c_idx, attr_name in stat_cols.items():
                if c_idx >= len(row):
                    continue
                cell = row[c_idx]
                t_num = parse_cell_number(cell.text)
                if t_num is None or t_num.is_inequality:
                    continue

                raw_stat = getattr(col_stats, attr_name)
                if raw_stat is None:
                    continue
                exp_dec_val = Decimal(raw_stat) if isinstance(raw_stat, int) else raw_stat
                exp_precision = 0 if isinstance(raw_stat, int) else 6

                status, expected_rounded = _compare_numeric_values(
                    t_num.value,
                    t_num.decimals,
                    t_num.is_percent,
                    exp_dec_val,
                    exp_precision,
                    False,
                    col_is_rate_like=t_num.is_percent,
                )
                if status == "match":
                    continue

                loc = Location(
                    source_file=src,
                    paragraph_index=table.paragraph_index,
                    table_index=table.index,
                    row=r_idx,
                    col=c_idx,
                    section=" > ".join(table.section_path) if table.section_path else None,
                )
                recomputed_str = f"{exp_dec_val:.4f}" if not isinstance(raw_stat, int) else str(raw_stat)
                if status == "rounding_slip":
                    findings.append(
                        Finding(
                            rule_id="RECON-006",
                            engine="reconcile",
                            severity=Severity.WARNING,
                            title="Descriptive statistic off-by-one rounding slip",
                            message=(
                                f"{t_name} ({row_label}, {headers[c_idx]}) = {cell.text.strip()}, "
                                f"recomputed from '{ds_label}' is {recomputed_str} (rounds to {expected_rounded})."
                            ),
                            location=loc,
                            evidence={
                                "variable": row_label,
                                "stat": headers[c_idx],
                                "observed": cell.text.strip(),
                                "recomputed": recomputed_str,
                                "expected_rounded": str(expected_rounded),
                            },
                            suggestion=f"Update {headers[c_idx]} for '{row_label}' to {expected_rounded}.",
                        )
                    )
                else:
                    findings.append(
                        Finding(
                            rule_id="RECON-005",
                            engine="reconcile",
                            severity=Severity.CRITICAL,
                            title="Descriptive statistic conflicts with recomputed source data",
                            message=(
                                f"{t_name} ({row_label}, {headers[c_idx]}) reports {cell.text.strip()}, "
                                f"but recomputing column '{col_stats.name}' in '{ds_label}' gives {recomputed_str}."
                            ),
                            location=loc,
                            evidence={
                                "variable": row_label,
                                "stat": headers[c_idx],
                                "observed": cell.text.strip(),
                                "recomputed": recomputed_str,
                                "data_source": ds_label,
                            },
                            suggestion=f"Re-verify {headers[c_idx]} of '{row_label}' (recomputed: {recomputed_str}).",
                        )
                    )
        return findings
