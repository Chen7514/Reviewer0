"""Bilingual (EN/ZH) deterministic numeric parser and claim extractor."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

MINUS_CHARS = "\u2212\u2013\u2014\ufe63\uff0d"  # −, –, —, ﹣, －

CURRENCY_PREFIX_RE = re.compile(r"^(?:US\$|USD|RMB|CNY|EUR|GBP|HK\$|\$|¥|￥|€|£)\s*", re.IGNORECASE)
STARS_SUFFIX_RE = re.compile(r"(\*{1,3}|†)$")

# Parenthesized standard error / t-stat or accounting negative
PAREN_NUMBER_RE = re.compile(
    r"^\(\s*([+\-]?\d{1,3}(?:,\d{3})*(?:\.\d+)?|[+\-]?\d+(?:\.\d+)?)\s*(%|％)?\s*\)$"
)

# Inequality notation like "< 0.001" or "p < 0.05"
INEQUALITY_RE = re.compile(
    r"^(?:p\s*)?([<>]=?|≤|≥)\s*([+\-]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?)\s*(\*{1,3})?$",
    re.IGNORECASE,
)

# General cell numeric value (optional sign, optional currency, digits, optional unit, optional stars)
CELL_NUM_RE = re.compile(
    r"^(?P<sign>[+\-])?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?)"
    r"\s*(?P<unit>%|％|pp|pct|bps|bp|百分点|个百分点|万亿|亿元|万元|亿|万|千|K|M|B|T)?"
    r"\s*(?P<stars>\*{1,3})?$",
    re.IGNORECASE,
)

# Inline coefficient + parenthesized SE/t like "0.452*** (0.112)" or "-1.23* (0.45)"
INLINE_COEF_SE_RE = re.compile(
    r"^(?P<coef>[+\-]?\d+(?:\.\d+)?)\s*(?P<stars>\*{1,3})?\s*\(\s*(?P<paren>[+\-]?\d+(?:\.\d+)?)\s*\)$"
)

# Prose noise masks to avoid mistaking years, dates, section numbers, and citation indices for metrics
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_INLINE_CODE_RE = re.compile(r"`[^`]+`")
_DATE_RE = re.compile(
    r"\b\d{4}[-/.]\d{1,2}(?:[-/.]\d{1,2})?\b|\d{4}\s*年(?:\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?)?"
)
_YEAR_RE = re.compile(r"(?<!\d)(?:19\d{2}|20[0-3]\d)(?:\s*[-–—~至]\s*(?:19\d{2}|20[0-3]\d))?(?!\d)")
_SECTION_REF_RE = re.compile(
    r"(?:\b(?:Section|Sec\.|Chapter|Ch\.|Eq\.|Equation|Appendix)\s*[A-Z]?\d+(?:\.\d+)*)"
    r"|(?:第\s*[一二三四五六七八九十\d.]+\s*[章节条款部分])"
    r"|(?:\d+(?:\.\d+)+\s*节)",
    re.IGNORECASE,
)
_FLOAT_LABEL_RE = re.compile(
    r"(?:\b(?:Table|Tab\.|Figure|Fig\.|Panel)\s*[A-Z]?\d+[a-z]?)"
    r"|(?:[图表]\s*[A-Z]?\d+[a-z]?)",
    re.IGNORECASE,
)
_BRACKET_CITE_RE = re.compile(r"\[\s*\d+(?:\s*[,，\-–—]\s*\d+)*\s*\]")

PROSE_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?P<sign>[+\-])?"
    r"(?P<currency>US\$|\$|¥|￥|€|£)?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s*(?P<unit>%|％|pp|bps|bp|百分点|个百分点|万亿|亿元|万元|亿|万|million|billion|thousand|M|B|K)?"
    r"(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

UNIT_MULTIPLIERS: dict[str, Decimal] = {
    "万": Decimal("1e4"),
    "万元": Decimal("1e4"),
    "亿": Decimal("1e8"),
    "亿元": Decimal("1e8"),
    "万亿": Decimal("1e12"),
    "千": Decimal("1e3"),
    "k": Decimal("1e3"),
    "thousand": Decimal("1e3"),
    "m": Decimal("1e6"),
    "million": Decimal("1e6"),
    "b": Decimal("1e9"),
    "billion": Decimal("1e9"),
    "t": Decimal("1e12"),
}


@dataclass(slots=True)
class ParsedNumber:
    raw: str
    value: Decimal
    decimals: int
    is_percent: bool = False
    is_pp: bool = False
    is_bps: bool = False
    is_parenthesized: bool = False
    is_inequality: bool = False
    inequality_op: str | None = None
    unit: str | None = None
    stars: int = 0
    secondary_paren_value: Decimal | None = None

    @property
    def unit_multiplier(self) -> Decimal:
        if not self.unit:
            return Decimal("1")
        return UNIT_MULTIPLIERS.get(self.unit.lower(), Decimal("1"))


@dataclass(slots=True)
class NumericClaim:
    raw: str
    value: Decimal
    decimals: int
    unit: str | None
    is_percent: bool
    is_pp: bool
    is_bps: bool
    start: int
    end: int
    sentence: str


def normalize_minus(text: str) -> str:
    for ch in MINUS_CHARS:
        text = text.replace(ch, "-")
    return text


def count_decimals(num_str: str) -> int:
    clean = num_str.replace(",", "").strip()
    if "e" in clean.lower():
        try:
            d = Decimal(clean)
            exp = d.as_tuple().exponent
            return -exp if isinstance(exp, int) and exp < 0 else 0
        except InvalidOperation:
            return 0
    if "." not in clean:
        return 0
    return len(clean.split(".", 1)[1])


def parse_cell_number(text: str) -> ParsedNumber | None:
    """Parse a table cell into a structured ParsedNumber, or return None if non-numeric."""
    raw = text.strip()
    if not raw:
        return None
    if raw in {"-", "--", "—", "–", "N/A", "NA", "n/a", "null", "None", "…", "..."}:
        return None

    norm = normalize_minus(raw)
    norm = re.sub(r"\s+", " ", norm).strip()

    # Check inline "coef*** (se)" format first
    m_inline = INLINE_COEF_SE_RE.match(norm)
    if m_inline:
        coef_s = m_inline.group("coef")
        paren_s = m_inline.group("paren")
        stars = len(m_inline.group("stars") or "")
        try:
            return ParsedNumber(
                raw=raw,
                value=Decimal(coef_s),
                decimals=count_decimals(coef_s),
                stars=stars,
                secondary_paren_value=Decimal(paren_s),
            )
        except InvalidOperation:
            return None

    # Check inequality notation like "< 0.001" or "p < 0.05**"
    m_ineq = INEQUALITY_RE.match(norm)
    if m_ineq:
        op = m_ineq.group(1)
        val_s = m_ineq.group(2)
        stars = len(m_ineq.group(3) or "")
        try:
            return ParsedNumber(
                raw=raw,
                value=Decimal(val_s),
                decimals=count_decimals(val_s),
                is_inequality=True,
                inequality_op=op,
                stars=stars,
            )
        except InvalidOperation:
            return None

    # Check parenthesized number like "(0.045)" (could be SE/t-stat or accounting negative)
    m_paren = PAREN_NUMBER_RE.match(norm)
    if m_paren:
        num_s = m_paren.group(1).replace(",", "")
        unit_s = m_paren.group(2)
        try:
            val = Decimal(num_s)
            return ParsedNumber(
                raw=raw,
                value=val,
                decimals=count_decimals(num_s),
                is_percent=bool(unit_s),
                is_parenthesized=True,
                unit="%" if unit_s else None,
            )
        except InvalidOperation:
            return None

    # Strip optional leading currency symbol
    body = CURRENCY_PREFIX_RE.sub("", norm).strip()
    # Handle sign before currency: "-$12.3"
    leading_sign = ""
    if body and norm.startswith("-") and not body.startswith("-"):
        leading_sign = "-"
    elif body and norm.startswith("+") and not body.startswith("+"):
        leading_sign = "+"

    m = CELL_NUM_RE.match(leading_sign + body)
    if not m:
        return None

    sign = m.group("sign") or ""
    num_s = m.group("num")
    unit = m.group("unit")
    stars = len(m.group("stars") or "")

    # Guard against standalone years like "2024" being treated weirdly? Still numeric for cells,
    # rules decide whether a column is a Year column.
    try:
        val = Decimal(sign + num_s.replace(",", ""))
    except InvalidOperation:
        return None

    unit_lower = unit.lower() if unit else ""
    is_percent = unit_lower in {"%", "％", "pct"}
    is_pp = unit_lower in {"pp", "百分点", "个百分点"}
    is_bps = unit_lower in {"bps", "bp"}

    return ParsedNumber(
        raw=raw,
        value=val,
        decimals=count_decimals(num_s),
        is_percent=is_percent,
        is_pp=is_pp,
        is_bps=is_bps,
        unit=unit,
        stars=stars,
    )


def mask_noise_spans(text: str) -> str:
    """Replace URLs, code spans, dates, years, section refs, float refs, and citations with spaces."""
    masked = text
    for pattern in (
        _URL_RE,
        _INLINE_CODE_RE,
        _DATE_RE,
        _SECTION_REF_RE,
        _FLOAT_LABEL_RE,
        _BRACKET_CITE_RE,
        _YEAR_RE,
    ):
        masked = pattern.sub(lambda m: " " * (m.end() - m.start()), masked)
    return masked


def extract_numeric_claims(text: str) -> list[NumericClaim]:
    """Extract numeric claims from prose while masking non-metric numbers (years, refs, dates)."""
    norm = normalize_minus(text)
    masked = mask_noise_spans(norm)
    claims: list[NumericClaim] = []

    for m in PROSE_NUMBER_RE.finditer(masked):
        sign = m.group("sign") or ""
        num_s = m.group("num")
        unit = m.group("unit")
        try:
            val = Decimal(sign + num_s.replace(",", ""))
        except InvalidOperation:
            continue

        unit_lower = unit.lower() if unit else ""
        is_percent = unit_lower in {"%", "％"}
        is_pp = unit_lower in {"pp", "百分点", "个百分点"}
        is_bps = unit_lower in {"bps", "bp"}

        claims.append(
            NumericClaim(
                raw=norm[m.start() : m.end()],
                value=val,
                decimals=count_decimals(num_s),
                unit=unit,
                is_percent=is_percent,
                is_pp=is_pp,
                is_bps=is_bps,
                start=m.start(),
                end=m.end(),
                sentence=norm,
            )
        )
    return claims
