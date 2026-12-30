"""OOXML-aware Word (.docx) parser producing DocumentIR."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from reviewer0.models import (
    CellIR,
    DocumentIR,
    FigureIR,
    ParagraphIR,
    ReferenceIR,
    RunStyleMeta,
    TableIR,
    TableStyleMeta,
)
from reviewer0.parsers import (
    detect_language_hint,
    is_references_heading,
    is_table_note,
    match_figure_caption,
    match_table_caption,
    parse_reference_entry,
)

HEADING_STYLE_RE = re.compile(r"^(?:Heading|标题)\s*(\d+)$", re.IGNORECASE)
IGNORED_SHADING_FILLS = {"", "auto", "none", "ffffff", "000000"}
IGNORED_BORDER_VALS = {"", "none", "nil"}


def _get_heading_level(paragraph: Paragraph) -> int | None:
    style_name = (paragraph.style.name if paragraph.style else "") or ""
    if style_name.lower() in {"title", "标题"}:
        return 1
    m = HEADING_STYLE_RE.match(style_name.strip())
    if m:
        return int(m.group(1))
    # Fallback to OOXML <w:pPr><w:outlineLvl w:val="..."/>
    p_pr = paragraph._p.find(qn("w:pPr"))
    if p_pr is not None:
        outline = p_pr.find(qn("w:outlineLvl"))
        if outline is not None:
            val = outline.get(qn("w:val"))
            if val is not None and val.isdigit():
                lvl = int(val) + 1
                if 1 <= lvl <= 6:
                    return lvl
    return None


def _extract_run_meta(r_elem: Any, *, is_hyperlink: bool = False, is_ins: bool = False, is_del: bool = False) -> RunStyleMeta | None:
    texts: list[str] = []
    for child in r_elem:
        tag = child.tag
        if tag in {qn("w:t"), qn("w:delText")} and child.text:
            texts.append(child.text)
    has_comment = r_elem.find(qn("w:commentReference")) is not None
    text = "".join(texts)

    r_pr = r_elem.find(qn("w:rPr"))
    font_color: str | None = None
    highlight_color: str | None = None
    shading_fill: str | None = None
    style_name: str | None = None

    if r_pr is not None:
        color_el = r_pr.find(qn("w:color"))
        if color_el is not None:
            val = (color_el.get(qn("w:val")) or "").strip()
            if val and val.lower() != "auto":
                font_color = val.upper()
        hl_el = r_pr.find(qn("w:highlight"))
        if hl_el is not None:
            val = (hl_el.get(qn("w:val")) or "").strip()
            if val and val.lower() != "none":
                highlight_color = val.lower()
        shd_el = r_pr.find(qn("w:shd"))
        if shd_el is not None:
            val = (shd_el.get(qn("w:fill")) or "").strip()
            if val and val.lower() not in {"auto", "none", "ffffff"}:
                shading_fill = val.upper()
        r_style = r_pr.find(qn("w:rStyle"))
        if r_style is not None:
            style_name = r_style.get(qn("w:val"))
            if style_name and "hyperlink" in style_name.lower():
                is_hyperlink = True

    if not text and not has_comment and not is_ins and not is_del:
        return None

    return RunStyleMeta(
        text=text,
        font_color=font_color,
        highlight_color=highlight_color,
        shading_fill=shading_fill,
        is_hyperlink=is_hyperlink,
        is_tracked_insert=is_ins,
        is_tracked_delete=is_del,
        has_comment_ref=has_comment,
        style_name=style_name,
    )


def _extract_paragraph_runs_and_text(p_elem: Any) -> tuple[str, list[RunStyleMeta]]:
    runs_meta: list[RunStyleMeta] = []
    visible_chunks: list[str] = []

    def walk(node: Any, *, in_hyperlink: bool = False, in_ins: bool = False, in_del: bool = False) -> None:
        for child in node:
            tag = child.tag
            if tag == qn("w:r"):
                meta = _extract_run_meta(
                    child,
                    is_hyperlink=in_hyperlink,
                    is_ins=in_ins,
                    is_del=in_del,
                )
                if meta is not None:
                    runs_meta.append(meta)
                    if not in_del:
                        visible_chunks.append(meta.text)
            elif tag == qn("w:hyperlink"):
                walk(child, in_hyperlink=True, in_ins=in_ins, in_del=in_del)
            elif tag == qn("w:ins"):
                walk(child, in_hyperlink=in_hyperlink, in_ins=True, in_del=in_del)
            elif tag == qn("w:del"):
                walk(child, in_hyperlink=in_hyperlink, in_ins=in_ins, in_del=True)
            elif tag == qn("w:commentRangeStart"):
                runs_meta.append(RunStyleMeta(text="", has_comment_ref=True))
            elif tag in {qn("w:smartTag"), qn("w:sdt"), qn("w:sdtContent")}:
                walk(child, in_hyperlink=in_hyperlink, in_ins=in_ins, in_del=in_del)

    walk(p_elem)
    return "".join(visible_chunks), runs_meta


def _border_is_visible(borders_el: Any, side: str) -> bool | None:
    if borders_el is None:
        return None
    side_el = borders_el.find(qn(f"w:{side}"))
    if side_el is None:
        return None
    val = (side_el.get(qn("w:val")) or "").strip().lower()
    return val not in IGNORED_BORDER_VALS


def _parse_table(
    tbl: Table,
    table_index: int,
    *,
    paragraph_index: int | None,
    section_path: list[str],
    pending_caption: tuple[str | None, str] | None,
) -> TableIR:
    tbl_el = tbl._tbl
    tbl_pr = tbl_el.find(qn("w:tblPr"))
    tbl_borders = tbl_pr.find(qn("w:tblBorders")) if tbl_pr is not None else None
    tbl_inside_v = _border_is_visible(tbl_borders, "insideV") is True
    tbl_left = _border_is_visible(tbl_borders, "left") is True
    tbl_right = _border_is_visible(tbl_borders, "right") is True

    raw_rows: list[list[CellIR]] = []
    vertical_border_cells = 0
    shaded_cells = 0
    shading_colors: set[str] = set()

    for r_idx, tr in enumerate(tbl_el.findall(qn("w:tr"))):
        row_cells: list[CellIR] = []
        col_cursor = 0
        for tc in tr.findall(qn("w:tc")):
            tc_pr = tc.find(qn("w:tcPr"))
            col_span = 1
            is_vmerge_cont = False
            shading_fill: str | None = None
            has_left = False
            has_right = False
            has_top = False
            has_bottom = False

            if tc_pr is not None:
                gs = tc_pr.find(qn("w:gridSpan"))
                if gs is not None and (gs.get(qn("w:val")) or "").isdigit():
                    col_span = int(gs.get(qn("w:val")))
                vm = tc_pr.find(qn("w:vMerge"))
                if vm is not None and (vm.get(qn("w:val")) or "").lower() != "restart":
                    is_vmerge_cont = True
                shd = tc_pr.find(qn("w:shd"))
                if shd is not None:
                    fill = (shd.get(qn("w:fill")) or "").strip()
                    if fill.lower() not in IGNORED_SHADING_FILLS:
                        shading_fill = fill.upper()
                        shaded_cells += 1
                        shading_colors.add(shading_fill)
                tc_borders = tc_pr.find(qn("w:tcBorders"))
                left_b = _border_is_visible(tc_borders, "left")
                right_b = _border_is_visible(tc_borders, "right")
                top_b = _border_is_visible(tc_borders, "top")
                bottom_b = _border_is_visible(tc_borders, "bottom")
                has_left = left_b if left_b is not None else (tbl_left if col_cursor == 0 else tbl_inside_v)
                has_right = right_b if right_b is not None else tbl_inside_v
                has_top = bool(top_b)
                has_bottom = bool(bottom_b)
            else:
                has_left = tbl_left if col_cursor == 0 else tbl_inside_v
                has_right = tbl_inside_v

            if has_left or has_right:
                vertical_border_cells += 1

            p_texts = []
            for p_el in tc.findall(qn("w:p")):
                txt, _ = _extract_paragraph_runs_and_text(p_el)
                if txt.strip():
                    p_texts.append(txt.strip())
            cell_text = " ".join(p_texts).strip()

            cell = CellIR(
                text=cell_text,
                row_index=r_idx,
                col_index=col_cursor,
                col_span=col_span,
                is_merged_continuation=is_vmerge_cont,
                shading_fill=shading_fill,
                has_left_border=has_left,
                has_right_border=has_right,
                has_top_border=has_top,
                has_bottom_border=has_bottom,
            )
            row_cells.append(cell)
            for span_offset in range(1, col_span):
                row_cells.append(
                    CellIR(
                        text=cell_text,
                        row_index=r_idx,
                        col_index=col_cursor + span_offset,
                        col_span=1,
                        is_merged_continuation=True,
                        shading_fill=shading_fill,
                    )
                )
            col_cursor += col_span

        if row_cells:
            raw_rows.append(row_cells)

    # First row (or rows marked with <w:tblHeader>) become headers
    header_row_count = 1 if raw_rows else 0
    tr_list = tbl_el.findall(qn("w:tr"))
    explicit_headers = 0
    for tr in tr_list:
        tr_pr = tr.find(qn("w:trPr"))
        if tr_pr is not None and tr_pr.find(qn("w:tblHeader")) is not None:
            explicit_headers += 1
        else:
            break
    if explicit_headers > 0:
        header_row_count = min(explicit_headers, len(raw_rows))

    headers = [[c.text for c in r] for r in raw_rows[:header_row_count]]
    body_rows = raw_rows[header_row_count:]
    # Re-index body rows relative to body start
    for b_idx, row in enumerate(body_rows):
        for cell in row:
            cell.row_index = b_idx

    has_vertical = tbl_inside_v or tbl_left or tbl_right or (vertical_border_cells > 0)
    style_meta = TableStyleMeta(
        has_vertical_borders=has_vertical,
        vertical_border_cells=vertical_border_cells,
        shaded_cells=shaded_cells,
        shading_colors=sorted(shading_colors),
    )

    table_id = pending_caption[0] if pending_caption else None
    caption = pending_caption[1] if pending_caption else None

    return TableIR(
        index=table_index,
        table_id=table_id,
        caption=caption,
        headers=headers,
        rows=body_rows,
        style_meta=style_meta,
        paragraph_index=paragraph_index,
        section_path=list(section_path),
    )


def parse_docx(path: str | Path) -> DocumentIR:
    """Parse a .docx file into unified DocumentIR preserving exact block order and OOXML styles."""
    p = Path(path)
    doc = Document(str(p))

    paragraphs: list[ParagraphIR] = []
    tables: list[TableIR] = []
    figures: list[FigureIR] = []
    references: list[ReferenceIR] = []

    section_stack: list[tuple[int, str]] = []
    pending_table_caption: tuple[str | None, str] | None = None
    last_table_waiting_note: TableIR | None = None
    in_references_section = False

    body = doc.element.body
    p_idx = 0
    t_idx = 0

    for child in body:
        tag = child.tag
        if tag == qn("w:p"):
            para = Paragraph(child, doc)
            text, runs_meta = _extract_paragraph_runs_and_text(child)
            clean_text = text.strip()
            heading_level = _get_heading_level(para)
            style_name = para.style.name if para.style else None

            if heading_level is not None and clean_text:
                while section_stack and section_stack[-1][0] >= heading_level:
                    section_stack.pop()
                section_stack.append((heading_level, clean_text))
                in_references_section = is_references_heading(clean_text)
                last_table_waiting_note = None
            elif clean_text and is_references_heading(clean_text):
                in_references_section = True
                last_table_waiting_note = None

            section_path = [title for _, title in section_stack]

            if clean_text or runs_meta:
                paragraphs.append(
                    ParagraphIR(
                        index=p_idx,
                        text=text,
                        heading_level=heading_level,
                        section_path=section_path,
                        style_name=style_name,
                        runs_meta=runs_meta,
                    )
                )

                # Attach table note if immediately after a table
                if last_table_waiting_note is not None and clean_text:
                    if is_table_note(clean_text) or clean_text.startswith("*"):
                        existing = last_table_waiting_note.note or ""
                        last_table_waiting_note.note = (existing + "\n" + clean_text).strip()
                    elif (
                        last_table_waiting_note.table_id is None
                        and match_table_caption(clean_text) is not None
                    ):
                        last_table_waiting_note.table_id = match_table_caption(clean_text)
                        last_table_waiting_note.caption = clean_text
                        last_table_waiting_note = None
                        p_idx += 1
                        continue
                    else:
                        last_table_waiting_note = None

                # Detect captions (also support bottom-captioned tables)
                if clean_text:
                    cap_tid = match_table_caption(clean_text)
                    if cap_tid is not None:
                        if last_table_waiting_note is not None and last_table_waiting_note.table_id is None:
                            last_table_waiting_note.table_id = cap_tid
                            last_table_waiting_note.caption = clean_text
                            last_table_waiting_note = None
                        else:
                            pending_table_caption = (cap_tid, clean_text)
                    else:
                        cap_fid = match_figure_caption(clean_text)
                        if cap_fid is not None:
                            figures.append(
                                FigureIR(
                                    index=len(figures),
                                    figure_id=cap_fid,
                                    caption=clean_text,
                                    paragraph_index=p_idx,
                                    section_path=section_path,
                                )
                            )
                            pending_table_caption = None
                        elif not is_table_note(clean_text) and len(clean_text) > 120:
                            pending_table_caption = None

                # Parse reference entry if inside References section
                if in_references_section and heading_level is None and clean_text and not is_references_heading(clean_text):
                    references.append(
                        parse_reference_entry(len(references), clean_text, paragraph_index=p_idx)
                    )

                p_idx += 1

        elif tag == qn("w:tbl"):
            tbl = Table(child, doc)
            section_path = [title for _, title in section_stack]
            table_ir = _parse_table(
                tbl,
                t_idx,
                paragraph_index=p_idx - 1 if p_idx > 0 else 0,
                section_path=section_path,
                pending_caption=pending_table_caption,
            )
            tables.append(table_ir)
            pending_table_caption = None
            last_table_waiting_note = table_ir
            t_idx += 1

    lang_hint = detect_language_hint([para.text for para in paragraphs])
    return DocumentIR(
        source_path=str(p),
        doc_type="docx",
        language_hint=lang_hint,
        paragraphs=paragraphs,
        tables=tables,
        figures=figures,
        references=references,
    )
