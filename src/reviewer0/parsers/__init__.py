"""Document and data parsers producing unified DocumentIR / DataSourceIR."""

from __future__ import annotations

import re
from pathlib import Path

from reviewer0.models import DocumentIR, LangHint, ReferenceIR

TABLE_CAPTION_RE = re.compile(
    r"^\s*(?:(?:\*\*)?\s*(?:Table|Tab\.)\s*(?P<id_en>[A-Z]?\d+(?:\.\d+)?)\b|(?:\*\*)?\s*表\s*(?P<id_zh>[A-Z]?\d+(?:[-.]\d+)?))",
    re.IGNORECASE,
)
FIGURE_CAPTION_RE = re.compile(
    r"^\s*(?:(?:\*\*)?\s*(?:Figure|Fig\.)\s*(?P<id_en>[A-Z]?\d+(?:\.\d+)?)\b|(?:\*\*)?\s*图\s*(?P<id_zh>[A-Z]?\d+(?:[-.]\d+)?))",
    re.IGNORECASE,
)
TABLE_NOTE_RE = re.compile(
    r"^\s*(?:Notes?|Source|Sources|Legend|注|说明|资料来源|数据来源)\s*[:：.]",
    re.IGNORECASE,
)
REF_SECTION_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s*)?(?:References|Bibliography|Works\s+Cited|参考文献|引用文献)\s*$",
    re.IGNORECASE,
)
_CAPTION_PROSE_AFTER_ID_RE = re.compile(
    r"^(?:(?:shows?|reports?|presents?|summarizes?|summarises?|displays?|illustrates?|compares?|lists?|depicts?|"
    r"demonstrates?|indicates?|reveals?|plots?|provides?|contains?|examines?|evaluates?|varies?|sweeps?|"
    r"gives?|estimates?|tests?|checks?|applies?|uses?|explores?|tracks?|maps?)\b|"
    r"(?:and\s+(?:Table|Tab\.|Figure|Fig\.))\b|"
    r"(?:to\s+\d+)\b|"
    r"(?:将|展示|显示|说明|给出|反映|比较|呈现|描绘|绘制|对比|列示|报告|汇报|表明|揭示))",
    re.IGNORECASE,
)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", re.IGNORECASE)
ARXIV_RE = re.compile(r"\barXiv\s*[:：]\s*(\d{4}\.\d{4,5}(?:v\d+)?)", re.IGNORECASE)
URL_STRIP_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
PAREN_YEAR_RE = re.compile(r"[(\uff08]\s*(19\d{2}|20[0-3]\d)([a-z])?\s*[)\uff09]")
YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
YEAR_SUFFIX_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)([a-z])?(?=\b|[,.;)\uff09])")
NUMERIC_REF_KEY_RE = re.compile(r"^\s*(?:\[(\d+)\]|(\d+)\.)\s+")
_DOT_SENTINEL = "\x00DOT\x00"
_NATBIB_PREFIX_RE = re.compile(
    r"^(?P<key>[^.(（]{2,55}?)\s*[(\uff08]\s*(?:19\d{2}|20[0-3]\d)[a-z]?\s*[)\uff09]\s+(?P<rest>[^.。].+)$"
)
_QUOTED_TITLE_RE = re.compile(r'["“《]([^"”》]{8,220})["”》]')
_GBT_TAG_RE = re.compile(r"\s*\[(?:J|M|C|D|R|S|P|N|EB/OL|J/OL|DB/OL)\]\s*$", re.IGNORECASE)
_ABBR_DOT_RE = re.compile(r"\b(?:et\s+al|Jr|Sr|Dr|Mr|Ms|No|Vol|pp|ed|eds)\.(?=\s)", re.IGNORECASE)
_INITIAL_DOT_RE = re.compile(r"(?<![A-Za-z\u00c0-\u024f])[A-Z\u00c0-\u00de]\.(?=\s)")


def detect_language_hint(texts: list[str]) -> LangHint:
    sample = " ".join(texts)[:8000]
    zh_chars = sum(1 for ch in sample if "\u4e00" <= ch <= "\u9fff")
    en_chars = sum(1 for ch in sample if ch.isascii() and ch.isalpha())
    total = zh_chars + en_chars
    if total == 0:
        return "en"
    zh_ratio = zh_chars / total
    if zh_ratio >= 0.35:
        return "zh" if en_chars < zh_chars * 1.5 else "mixed"
    if zh_ratio >= 0.08:
        return "mixed"
    return "en"


def _looks_like_prose_sentence(clean: str, match_end: int) -> bool:
    tail = clean[match_end:].lstrip()
    if not tail:
        return False
    # True captions with explicit separator punctuation (":", "：", "—", "–", " - ")
    if tail[0] in {":", "：", "—", "–"} or (tail[0] == "-" and len(tail) > 1 and tail[1].isspace()):
        after_delim = tail[1:].strip()
        if not after_delim or len(clean) > 1200:
            return True
        return bool(re.match(r"^(?:see|refer\s+to)\s+", after_delim, re.IGNORECASE))
    # APA / IEEE / LaTeX captions with "." or "。" immediately after the ID
    if tail[0] in {".", "。"}:
        after_delim = tail[1:].strip()
        return len(after_delim) < 2 or len(clean) > 1200
    if len(clean) > 120:
        return True
    if _CAPTION_PROSE_AFTER_ID_RE.match(tail):
        return True
    # Multi-sentence text with an internal period/Chinese full stop is prose, not a caption
    stripped_tail = tail.rstrip(".。")
    return ("。" in stripped_tail) or bool(re.search(r"\.\s+[A-Z]", stripped_tail))


def match_table_caption(text: str) -> str | None:
    clean = text.strip().lstrip("#").strip()
    m = TABLE_CAPTION_RE.match(clean)
    if not m or _looks_like_prose_sentence(clean, m.end()):
        return None
    return (m.group("id_en") or m.group("id_zh") or "").strip()


def match_figure_caption(text: str) -> str | None:
    clean = text.strip().lstrip("#").strip()
    m = FIGURE_CAPTION_RE.match(clean)
    if not m or _looks_like_prose_sentence(clean, m.end()):
        return None
    return (m.group("id_en") or m.group("id_zh") or "").strip()


def is_table_note(text: str) -> bool:
    return bool(TABLE_NOTE_RE.match(text.strip().lstrip("*_ ")))


def is_references_heading(text: str) -> bool:
    return bool(REF_SECTION_RE.match(text.strip().lstrip("#").strip()))


def _fold_ascii_simple(text: str) -> str:
    import unicodedata

    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    ).lower()


def _protect_dots(text: str) -> str:
    out = _ABBR_DOT_RE.sub(lambda m: m.group(0)[:-1] + _DOT_SENTINEL, text)
    out = _INITIAL_DOT_RE.sub(lambda m: m.group(0)[:-1] + _DOT_SENTINEL, out)
    return out


def _restore_dots(text: str) -> str:
    return text.replace(_DOT_SENTINEL, ".")


def _extract_reference_title(body_no_doi: str) -> str | None:
    m_quoted = _QUOTED_TITLE_RE.search(body_no_doi)
    if m_quoted:
        return _GBT_TAG_RE.sub("", m_quoted.group(1).strip()).strip() or None

    work_body = body_no_doi
    m_natbib = _NATBIB_PREFIX_RE.match(work_body)
    if m_natbib:
        key_txt = m_natbib.group("key").strip()
        rest_txt = m_natbib.group("rest").strip()
        key_tokens = [t for t in re.split(r"[^A-Za-z\u00c0-\u024f]+", key_txt) if len(t) >= 3]
        if key_tokens and _fold_ascii_simple(key_tokens[0]) in _fold_ascii_simple(rest_txt[:140]):
            work_body = rest_txt

    protected = _protect_dots(work_body)
    parts = [_restore_dots(p).strip() for p in re.split(r"[.。](?:\s+|$)", protected) if p.strip()]

    # APA style: "(YYYY[a-z]?). <Title>" with explicit period after closing paren
    m_after_year = re.search(
        r"[（(]\s*(?:19\d{2}|20[0-3]\d)[a-z]?\s*[)）]\s*[.。]\s*([^.。]+)",
        protected,
    )
    if m_after_year:
        cand = _GBT_TAG_RE.sub("", _restore_dots(m_after_year.group(1)).strip()).strip()
        if len(cand) >= 6:
            return cand

    non_year_parts = [
        _GBT_TAG_RE.sub("", p).strip()
        for p in parts[1:]
        if not re.match(r"^[（(]?\s*(?:19\d{2}|20[0-3]\d)[a-z]?\s*[)）]?$", p)
    ]
    for p in non_year_parts:
        if len(p) >= 6:
            return p
    return parts[0] if parts else None


def parse_reference_entry(index: int, raw_text: str, paragraph_index: int | None = None) -> ReferenceIR:
    clean = raw_text.strip()
    cite_key: str | None = None
    m_key = NUMERIC_REF_KEY_RE.match(clean)
    if m_key:
        cite_key = m_key.group(1) or m_key.group(2)

    m_doi = DOI_RE.search(clean)
    doi = m_doi.group(1).rstrip(".,;)") if m_doi else None

    m_arxiv = ARXIV_RE.search(clean)
    arxiv_id = m_arxiv.group(1) if m_arxiv else None

    clean_for_year = URL_STRIP_RE.sub(" ", clean)
    clean_for_year = DOI_RE.sub(" ", clean_for_year)
    clean_for_year = ARXIV_RE.sub(" ", clean_for_year)
    m_paren_year = PAREN_YEAR_RE.search(clean_for_year)
    year_suffix: str | None = None
    if m_paren_year:
        year: int | None = int(m_paren_year.group(1))
        if m_paren_year.group(2):
            year_suffix = m_paren_year.group(2).lower()
    else:
        m_ys = YEAR_SUFFIX_RE.search(clean_for_year)
        if m_ys:
            year = int(m_ys.group(1))
            if m_ys.group(2):
                year_suffix = m_ys.group(2).lower()
        else:
            years = [int(y) for y in YEAR_RE.findall(clean_for_year)]
            year = years[0] if years else None

    zh_count = sum(1 for ch in clean if "\u4e00" <= ch <= "\u9fff")
    lang: str = "zh" if zh_count >= 4 else "en"

    body = NUMERIC_REF_KEY_RE.sub("", clean).strip()
    body_no_doi = DOI_RE.sub("", body)
    body_no_doi = re.sub(r"\bDOI\s*[:：]?\s*$", "", body_no_doi, flags=re.IGNORECASE).strip()
    title_guess = _extract_reference_title(body_no_doi)
    parts = [p.strip() for p in re.split(r"[.。](?:\s+|$)", body_no_doi) if p.strip()]
    authors = [parts[0]] if parts else []

    return ReferenceIR(
        index=index,
        raw_text=clean,
        cite_key=cite_key,
        doi=doi,
        arxiv_id=arxiv_id,
        year=year,
        year_suffix=year_suffix,
        authors=authors,
        title_guess=title_guess,
        lang="zh" if lang == "zh" else "en",
        paragraph_index=paragraph_index,
    )


def parse_document(path: str | Path) -> DocumentIR:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Document not found: {p}")
    suffix = p.suffix.lower()
    if suffix == ".docx":
        from reviewer0.parsers.docx_parser import parse_docx

        return parse_docx(p)
    if suffix in {".md", ".markdown", ".txt"}:
        from reviewer0.parsers.markdown_parser import parse_markdown

        return parse_markdown(p)
    if suffix in {".tex", ".latex"}:
        from reviewer0.parsers.latex_parser import parse_latex

        return parse_latex(p)
    if suffix == ".pdf":
        from reviewer0.parsers.pdf_parser import parse_pdf

        return parse_pdf(p)
    raise ValueError(f"Unsupported document format '{suffix}'. Supported: .docx, .md, .markdown, .txt, .tex, .pdf")


__all__ = [
    "detect_language_hint",
    "is_references_heading",
    "is_table_note",
    "match_figure_caption",
    "match_table_caption",
    "parse_document",
    "parse_reference_entry",
]
