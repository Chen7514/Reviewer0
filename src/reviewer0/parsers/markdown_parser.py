"""Pure-Python Markdown parser producing unified DocumentIR."""

from __future__ import annotations

import re
from pathlib import Path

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

ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$")
_IGNORE_COMMENT_RE = re.compile(r"<!--\s*r0-ignore\s*:\s*([A-Za-z0-9_,\s\-]+)\s*-->", re.IGNORECASE)


def _split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _looks_like_pipe_row(line: str) -> bool:
    s = line.strip()
    return "|" in s and not s.startswith(">")


def parse_markdown(path: str | Path) -> DocumentIR:
    """Parse a Markdown (.md / .txt) document into DocumentIR."""
    p = Path(path)
    raw = p.read_text(encoding="utf-8-sig")
    return parse_markdown_text(raw, source_path=str(p))


def parse_markdown_text(raw: str, *, source_path: str = "<memory>.md") -> DocumentIR:
    suppressed_rules: list[str] = []
    for m_ig in _IGNORE_COMMENT_RE.finditer(raw):
        for tok in m_ig.group(1).split(","):
            t = tok.strip().upper()
            if t and t not in suppressed_rules:
                suppressed_rules.append(t)
    lines = raw.splitlines()
    paragraphs: list[ParagraphIR] = []
    tables: list[TableIR] = []
    figures: list[FigureIR] = []
    references: list[ReferenceIR] = []

    section_stack: list[tuple[int, str]] = []
    pending_table_caption: tuple[str | None, str] | None = None
    last_table_waiting_note: TableIR | None = None
    in_references_section = False

    in_code_block = False
    code_lines: list[str] = []
    para_buf: list[str] = []

    def flush_paragraph() -> None:
        nonlocal pending_table_caption, last_table_waiting_note, in_references_section
        if not para_buf:
            return
        text = "\n".join(para_buf).strip()
        para_buf.clear()
        if not text:
            return
        p_idx = len(paragraphs)
        section_path = [t for _, t in section_stack]
        paragraphs.append(
            ParagraphIR(
                index=p_idx,
                text=text,
                heading_level=None,
                section_path=section_path,
            )
        )

        if last_table_waiting_note is not None:
            if is_table_note(text) or text.lstrip("*_ ").startswith("*"):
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
            if last_table_waiting_note is not None and last_table_waiting_note.table_id is None:
                last_table_waiting_note.table_id = cap_tid
                last_table_waiting_note.caption = text
                last_table_waiting_note = None
            else:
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
                        section_path=section_path,
                    )
                )
                pending_table_caption = None
            elif len(text) > 120:
                pending_table_caption = None

        if in_references_section:
            # Handle line-by-line references inside a paragraph block
            for line in text.splitlines():
                entry = line.strip()
                if entry and not is_references_heading(entry):
                    references.append(
                        parse_reference_entry(len(references), entry, paragraph_index=p_idx)
                    )

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]

        # Handle fenced code blocks
        if FENCE_RE.match(line):
            flush_paragraph()
            if not in_code_block:
                in_code_block = True
                code_lines = [line]
            else:
                code_lines.append(line)
                paragraphs.append(
                    ParagraphIR(
                        index=len(paragraphs),
                        text="\n".join(code_lines),
                        section_path=[t for _, t in section_stack],
                        is_code_block=True,
                    )
                )
                code_lines = []
                in_code_block = False
            i += 1
            continue

        if in_code_block:
            code_lines.append(line)
            i += 1
            continue

        # Blank line flushes paragraph
        if not line.strip():
            flush_paragraph()
            i += 1
            continue

        # ATX Heading
        m_head = ATX_HEADING_RE.match(line)
        if m_head:
            flush_paragraph()
            level = len(m_head.group(1))
            title = m_head.group(2).strip()
            while section_stack and section_stack[-1][0] >= level:
                section_stack.pop()
            section_stack.append((level, title))
            in_references_section = is_references_heading(title)
            last_table_waiting_note = None
            paragraphs.append(
                ParagraphIR(
                    index=len(paragraphs),
                    text=title,
                    heading_level=level,
                    section_path=[t for _, t in section_stack],
                )
            )
            i += 1
            continue

        # GFM Pipe Table (header row + separator row)
        if i + 1 < n and _looks_like_pipe_row(line) and TABLE_SEP_RE.match(lines[i + 1]):
            flush_paragraph()
            header_cells = _split_md_row(line)
            i += 2
            body_rows: list[list[CellIR]] = []
            r_idx = 0
            while i < n and _looks_like_pipe_row(lines[i]) and lines[i].strip():
                vals = _split_md_row(lines[i])
                row_cells = [
                    CellIR(text=val, row_index=r_idx, col_index=c_idx)
                    for c_idx, val in enumerate(vals)
                ]
                body_rows.append(row_cells)
                r_idx += 1
                i += 1

            table_ir = TableIR(
                index=len(tables),
                table_id=pending_table_caption[0] if pending_table_caption else None,
                caption=pending_table_caption[1] if pending_table_caption else None,
                headers=[header_cells],
                rows=body_rows,
                paragraph_index=max(0, len(paragraphs) - 1),
                section_path=[t for _, t in section_stack],
            )
            tables.append(table_ir)
            pending_table_caption = None
            last_table_waiting_note = table_ir
            continue

        # Reference entries separated by single lines
        if in_references_section and re.match(r"^\s*(?:\[\d+\]|\d+\.|[-*]\s+)", line):
            flush_paragraph()
            para_buf.append(line)
            flush_paragraph()
            i += 1
            continue

        para_buf.append(line)
        i += 1

    flush_paragraph()
    if in_code_block and code_lines:
        paragraphs.append(
            ParagraphIR(
                index=len(paragraphs),
                text="\n".join(code_lines),
                section_path=[t for _, t in section_stack],
                is_code_block=True,
            )
        )

    lang_hint = detect_language_hint([p_ir.text for p_ir in paragraphs if not p_ir.is_code_block])
    return DocumentIR(
        source_path=source_path,
        doc_type="markdown",
        language_hint=lang_hint,
        paragraphs=paragraphs,
        tables=tables,
        figures=figures,
        references=references,
        metadata={"suppressed_rules": suppressed_rules} if suppressed_rules else {},
    )
