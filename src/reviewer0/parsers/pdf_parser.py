"""Native PDF (.pdf) parser powered by optional pdfplumber dependency."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from reviewer0.models import (
    CellIR,
    DocumentIR,
    FigureIR,
    ParagraphIR,
    ReferenceIR,
    TableIR,
)
from reviewer0.parsers import (
    detect_language_hint,
    is_references_heading,
    is_table_note,
    match_figure_caption,
    match_table_caption,
    parse_reference_entry,
)

_PAGE_NUM_RE = re.compile(
    r"^\s*(?:[-–—]\s*)?(?:Page\s+)?\d{1,4}(?:\s*(?:/|of)\s*\d{1,4})?(?:\s*[-–—])?\s*$",
    re.IGNORECASE,
)
_CONTINUED_CAP_RE = re.compile(r"(?:\(\s*continued\s*\)|cont\.\)|续表|（续）|\(续\))", re.IGNORECASE)
_HYPHEN_END_RE = re.compile(r"([A-Za-z]{2,})-$")
_NUMBERED_HEADING_RE = re.compile(r"^\d+(?:\.\d+)*\.?\s+[A-Z\u4e00-\u9fff]")
_STANDARD_HEADING_RE = re.compile(
    r"^(?:Abstract|Introduction|Background|Literature\s+Review|Methodology|Methods|Data|"
    r"Results|Discussion|Conclusion|Conclusions|References|Bibliography|Appendix|"
    r"摘要|引言|文献综述|研究方法|数据与方法|实证结果|结论|参考文献|附录)\s*$",
    re.IGNORECASE,
)
_NUMERIC_REF_START_RE = re.compile(r"^\s*(?:\[\d+\]|\d+\.)\s+")
_AUTHOR_REF_START_RE = re.compile(r"^\s*(?:[A-Z\u00c0-\u024f][A-Za-z\u00c0-\u024f'\-]+|[\u4e00-\u9fff]{2,4})")
_REF_YEAR_RE = re.compile(r"\b(?:19\d{2}|20[0-3]\d)[a-z]?\b")
_REF_END_RE = re.compile(r"(?:[.。)]|10\.\d{4,9}/\S+|\d{4}\.\d{4,5}(?:v\d+)?|\d+\s*[-–—]\s*\d+)\s*$")


@dataclass(slots=True)
class PdfPageData:
    page_number: int
    lines: list[str] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)


def _norm_header_footer(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip())


def _is_heading_line(line: str) -> tuple[int, str] | None:
    s = line.strip()
    if not s or len(s) > 90:
        return None
    if _STANDARD_HEADING_RE.match(s):
        return (1, s)
    m = _NUMBERED_HEADING_RE.match(s)
    if not m:
        return None
    if s.endswith(("?", "？", ":", "：", ".", "。", ",", "，", ";", "；")):
        return None
    if any(ch in s for ch in ("，", "；", "？", "。")):
        return None
    parts = s.split(None, 1)
    if len(parts) < 2:
        return None
    prefix = parts[0].rstrip(".")
    body = parts[1].strip()
    if len(body) < 2:
        return None
    if len(body) == 2 and body.isascii() and body.isalpha():
        return None
    depth = min(3, prefix.count(".") + 1)
    if depth == 1 and len(s) > 35:
        return None
    if depth >= 2 and len(s) > 60:
        return None
    return (depth, s)


def _join_wrapped_lines(lines: list[str]) -> str:
    if not lines:
        return ""
    out = lines[0].strip()
    for nxt_raw in lines[1:]:
        nxt = nxt_raw.strip()
        if not nxt:
            continue
        out = out[:-1] + nxt if _HYPHEN_END_RE.search(out) and nxt[0].islower() else f"{out} {nxt}"
    return out


def _assemble_pdf_references(lines: list[str]) -> list[ReferenceIR]:
    entries: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            txt = _join_wrapped_lines(buf).strip()
            if txt:
                entries.append(txt)
            buf.clear()

    for raw in lines:
        ln = raw.strip()
        if not ln:
            flush()
            continue
        if _NUMERIC_REF_START_RE.match(ln):
            flush()
            buf.append(ln)
            continue
        if buf:
            joined = _join_wrapped_lines(buf)
            if (
                _REF_YEAR_RE.search(joined)
                and _REF_END_RE.search(joined)
                and _AUTHOR_REF_START_RE.match(ln)
                and not ln[0].islower()
            ):
                flush()
        buf.append(ln)
    flush()
    return [parse_reference_entry(i, txt, paragraph_index=None) for i, txt in enumerate(entries)]


def _extract_pdf_pages(path: Path) -> list[PdfPageData]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise ValueError(
            'PDF support requires the optional "pdf" extra. Install it with: pip install "reviewer0[pdf]"'
        ) from exc

    pages_out: list[PdfPageData] = []
    with pdfplumber.open(str(path)) as pdf:
        for p_num, page in enumerate(pdf.pages, 1):
            detected_tables = page.find_tables()
            if not detected_tables and (
                len(getattr(page, "lines", []) or []) >= 2
                or len(getattr(page, "edges", []) or []) >= 2
            ):
                detected_tables = page.find_tables(
                    table_settings={
                        "horizontal_strategy": "lines",
                        "vertical_strategy": "text",
                    }
                )

            accepted_tables: list[list[list[str]]] = []
            bboxes: list[tuple[float, float, float, float]] = []
            for t in detected_tables:
                raw_rows = t.extract() or []
                clean_rows: list[list[str]] = []
                for row in raw_rows:
                    cleaned = [(" ".join(str(c).split()) if c is not None else "") for c in row]
                    if any(cleaned):
                        clean_rows.append(cleaned)
                max_cols = max((len(r) for r in clean_rows), default=0)
                non_empty = sum(1 for r in clean_rows for c in r if c)
                if len(clean_rows) >= 2 and max_cols >= 2 and non_empty >= 2:
                    accepted_tables.append(clean_rows)
                    if getattr(t, "bbox", None):
                        bboxes.append(t.bbox)

            if bboxes:
                def _outside_tables(obj: dict[str, Any], _bboxes: list[tuple[float, float, float, float]] = bboxes) -> bool:
                    x0 = obj.get("x0")
                    x1 = obj.get("x1")
                    top = obj.get("top")
                    bottom = obj.get("bottom")
                    if x0 is None or x1 is None or top is None or bottom is None:
                        return True
                    cx = (x0 + x1) / 2.0
                    cy = (top + bottom) / 2.0
                    return not any(bx0 <= cx <= bx1 and btop <= cy <= bbot for bx0, btop, bx1, bbot in _bboxes)

                text_page = page.filter(_outside_tables)
            else:
                text_page = page

            text = text_page.extract_text(layout=False) or ""
            lines = text.splitlines()
            pages_out.append(PdfPageData(page_number=p_num, lines=lines, tables=accepted_tables))
    return pages_out


def build_document_from_pdf_pages(
    pages: list[PdfPageData],
    *,
    source_path: str = "<memory>.pdf",
) -> DocumentIR:
    """Assemble cleaned PdfPageData objects into a unified DocumentIR."""
    # Detect recurring running headers / footers across 3+ page PDFs
    header_counts: Counter[str] = Counter()
    footer_counts: Counter[str] = Counter()
    if len(pages) >= 3:
        for pg in pages:
            non_empty = [ln.strip() for ln in pg.lines if ln.strip()]
            if non_empty:
                header_counts[_norm_header_footer(non_empty[0])] += 1
                if len(non_empty) >= 2:
                    footer_counts[_norm_header_footer(non_empty[-1])] += 1
    threshold = max(2, int(len(pages) * 0.5))
    repeated_headers = {k for k, v in header_counts.items() if v >= threshold}
    repeated_footers = {k for k, v in footer_counts.items() if v >= threshold}

    paragraphs: list[ParagraphIR] = []
    tables: list[TableIR] = []
    figures: list[FigureIR] = []
    ref_lines: list[str] = []

    section_stack: list[tuple[int, str]] = []
    pending_table_caption: tuple[str | None, str] | None = None
    last_table_waiting_note: TableIR | None = None
    in_references_section = False
    para_buf: list[str] = []

    def flush_para() -> None:
        nonlocal pending_table_caption, last_table_waiting_note
        if not para_buf:
            return
        text = _join_wrapped_lines(para_buf).strip()
        para_buf.clear()
        if not text:
            return
        p_idx = len(paragraphs)
        sec_path = [t for _, t in section_stack]
        paragraphs.append(
            ParagraphIR(
                index=p_idx,
                text=text,
                heading_level=None,
                section_path=sec_path,
            )
        )
        if last_table_waiting_note is not None:
            if is_table_note(text) or text.startswith("*"):
                existing = last_table_waiting_note.note or ""
                last_table_waiting_note.note = (existing + "\n" + text).strip()
            else:
                cap_tid_check = match_table_caption(text)
                if cap_tid_check is not None and last_table_waiting_note.table_id is None:
                    last_table_waiting_note.table_id = cap_tid_check
                    last_table_waiting_note.caption = text
                    last_table_waiting_note = None
                    return
                last_table_waiting_note = None

        cap_tid = match_table_caption(text)
        if cap_tid is not None:
            if pending_table_caption is not None and not _CONTINUED_CAP_RE.search(text):
                tables.append(
                    TableIR(
                        index=len(tables),
                        table_id=pending_table_caption[0],
                        caption=pending_table_caption[1],
                        headers=[],
                        rows=[],
                        paragraph_index=max(0, len(paragraphs) - 1),
                        section_path=sec_path,
                    )
                )
            pending_table_caption = (cap_tid, text)
        else:
            cap_fid = match_figure_caption(text)
            if cap_fid is not None:
                figures.append(
                    FigureIR(
                        index=len(figures),
                        figure_id=cap_fid,
                        caption=text,
                        paragraph_index=p_idx,
                        section_path=sec_path,
                    )
                )
                pending_table_caption = None
            elif len(text) > 120:
                pending_table_caption = None

    for pg in pages:
        non_empty_indices = [i for i, ln in enumerate(pg.lines) if ln.strip()]
        first_idx = non_empty_indices[0] if non_empty_indices else -1
        last_idx = non_empty_indices[-1] if non_empty_indices else -1

        for idx, raw_ln in enumerate(pg.lines):
            s = raw_ln.strip()
            if not s:
                if not in_references_section:
                    flush_para()
                else:
                    ref_lines.append("")
                continue
            if _PAGE_NUM_RE.match(s):
                continue
            if len(pages) >= 3:
                norm_s = _norm_header_footer(s)
                if (idx == first_idx and norm_s in repeated_headers) or (
                    idx == last_idx and norm_s in repeated_footers
                ):
                    continue

            if is_references_heading(s):
                flush_para()
                while section_stack and section_stack[-1][0] >= 1:
                    section_stack.pop()
                section_stack.append((1, s))
                in_references_section = True
                last_table_waiting_note = None
                paragraphs.append(
                    ParagraphIR(
                        index=len(paragraphs),
                        text=s,
                        heading_level=1,
                        section_path=[t for _, t in section_stack],
                    )
                )
                continue

            if in_references_section:
                ref_lines.append(s)
                continue

            head = _is_heading_line(s)
            if head is not None and match_table_caption(s) is None and match_figure_caption(s) is None:
                flush_para()
                lvl, title = head
                while section_stack and section_stack[-1][0] >= lvl:
                    section_stack.pop()
                section_stack.append((lvl, title))
                last_table_waiting_note = None
                paragraphs.append(
                    ParagraphIR(
                        index=len(paragraphs),
                        text=title,
                        heading_level=lvl,
                        section_path=[t for _, t in section_stack],
                    )
                )
                continue

            if match_table_caption(s) is not None or match_figure_caption(s) is not None or is_table_note(s):
                flush_para()
                para_buf.append(s)
                flush_para()
                continue

            para_buf.append(s)

        if not in_references_section:
            flush_para()

        # Append or stitch tables extracted from this page
        for raw_tbl in pg.tables:
            if not raw_tbl:
                continue
            header_row = [c.strip() for c in raw_tbl[0]]
            body_raw = raw_tbl[1:]
            is_continued_cap = bool(
                pending_table_caption and _CONTINUED_CAP_RE.search(pending_table_caption[1])
            )
            can_stitch = False
            if tables:
                prev = tables[-1]
                prev_hdr = prev.headers[0] if prev.headers else []
                same_cols = len(prev_hdr) == len(header_row) and len(prev_hdr) >= 2
                repeated_hdr = same_cols and [h.lower() for h in prev_hdr] == [h.lower() for h in header_row]
                if same_cols and (is_continued_cap or (pending_table_caption is None and repeated_hdr)):
                    can_stitch = True

            if can_stitch:
                prev = tables[-1]
                rows_to_add = body_raw if [h.lower() for h in prev.headers[0]] == [h.lower() for h in header_row] else raw_tbl
                base_r = len(prev.rows)
                for off, r_vals in enumerate(rows_to_add):
                    prev.rows.append(
                        [CellIR(text=v, row_index=base_r + off, col_index=c_i) for c_i, v in enumerate(r_vals)]
                    )
                pending_table_caption = None
                last_table_waiting_note = prev
                continue

            body_cells = [
                [CellIR(text=v, row_index=r_i, col_index=c_i) for c_i, v in enumerate(r_vals)]
                for r_i, r_vals in enumerate(body_raw)
            ]
            t_ir = TableIR(
                index=len(tables),
                table_id=pending_table_caption[0] if pending_table_caption else None,
                caption=pending_table_caption[1] if pending_table_caption else None,
                headers=[header_row],
                rows=body_cells,
                paragraph_index=max(0, len(paragraphs) - 1),
                section_path=[t for _, t in section_stack],
            )
            tables.append(t_ir)
            pending_table_caption = None
            last_table_waiting_note = t_ir

        if pending_table_caption is not None:
            tables.append(
                TableIR(
                    index=len(tables),
                    table_id=pending_table_caption[0],
                    caption=pending_table_caption[1],
                    headers=[],
                    rows=[],
                    paragraph_index=max(0, len(paragraphs) - 1),
                    section_path=[t for _, t in section_stack],
                )
            )
            pending_table_caption = None

    references = _assemble_pdf_references(ref_lines) if ref_lines else []
    lang_hint = detect_language_hint([p.text for p in paragraphs])
    return DocumentIR(
        source_path=source_path,
        doc_type="pdf",
        language_hint=lang_hint,
        paragraphs=paragraphs,
        tables=tables,
        figures=figures,
        references=references,
        metadata={"pdf_pages": len(pages)},
    )


def parse_pdf(path: str | Path) -> DocumentIR:
    """Parse a .pdf file into DocumentIR using optional pdfplumber dependency."""
    p = Path(path)
    pages = _extract_pdf_pages(p)
    return build_document_from_pdf_pages(pages, source_path=str(p))


__all__ = ["PdfPageData", "build_document_from_pdf_pages", "parse_pdf"]
