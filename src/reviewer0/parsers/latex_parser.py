"""Pure-Python native LaTeX (.tex) and BibTeX (.bib) parser producing unified DocumentIR."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from reviewer0.models import (
    CellIR,
    DocumentIR,
    FigureIR,
    ParagraphIR,
    ReferenceIR,
    TableIR,
    TableStyleMeta,
)
from reviewer0.parsers import (
    detect_language_hint,
    parse_reference_entry,
)

# Comment stripping (preserves escaped \%)
_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_IGNORE_TEX_RE = re.compile(r"(?<!\\)%\s*r0-ignore\s*:\s*([A-Za-z0-9_,\s\-]+)", re.IGNORECASE)

# Includes & bibliography directives
_INPUT_RE = re.compile(r"\\(?:input|include)\s*\{([^}]+)\}")
_BIB_CMD_RE = re.compile(r"\\(?:bibliography|addbibresource)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")

# Document body & sectioning
_DOC_ENV_RE = re.compile(r"\\begin\{document\}(.*?)\\end\{document\}", re.DOTALL)
_SECTION_CMD_RE = re.compile(
    r"\\(?P<cmd>section|subsection|subsubsection|paragraph)\*?(?:\[[^\]]*\])?\s*\{",
)
_SECTION_LEVEL = {
    "section": 1,
    "subsection": 2,
    "subsubsection": 3,
    "paragraph": 4,
}

# Float & code environments
_ENV_BLOCK_RE = re.compile(
    r"\\begin\{(?P<env>table\*?|sidewaystable|figure\*?|verbatim|lstlisting|minted|thebibliography)\}"
    r"(?:\[[^\]]*\])?"
    r"(?P<body>.*?)"
    r"\\end\{(?P=env)\}",
    re.DOTALL,
)
_TABULAR_RE = re.compile(
    r"\\begin\{(?P<env>tabular\*?|tabularx|longtable)\}"
    r"(?:\{[^}]*\})?"  # optional width for tabular*/tabularx
    r"(?:\[[^\]]*\])?"
    r"\s*\{(?P<colspec>[^{}]*(?:\{[^{}]*\}[^{}]*)*)\}"
    r"(?P<body>.*?)"
    r"\\end\{(?P=env)\}",
    re.DOTALL,
)
_LABEL_RE = re.compile(r"\\label\s*\{([^}]+)\}")
_CAPTION_CMD_RE = re.compile(r"\\caption\*?(?:\[[^\]]*\])?\s*\{")
_TODO_CMD_RE = re.compile(r"\\(?:todo|TODO|fixme|FIXME)\*?(?:\[[^\]]*\])?\s*\{")

# Citations & cross-references
_CITE_CMD_RE = re.compile(
    r"\\(?:cite|citep|citet|citealt|citealp|citeauthor|citeyear|parencite|textcite|autocite|footcite)\*?"
    r"(?:\[[^\]]*\]){0,2}\s*\{([^}]+)\}"
)
_REF_CMD_RE = re.compile(
    r"\\(?P<cmd>eqref|autoref|cref|Cref|ref)\s*\{([^}]+)\}"
)

# Common LaTeX accent sequences
_DIACRITIC_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r'\\"(?:\{u\}|u)'), "ü"),
    (re.compile(r'\\"(?:\{U\}|U)'), "Ü"),
    (re.compile(r'\\"(?:\{o\}|o)'), "ö"),
    (re.compile(r'\\"(?:\{O\}|O)'), "Ö"),
    (re.compile(r'\\"(?:\{a\}|a)'), "ä"),
    (re.compile(r'\\"(?:\{A\}|A)'), "Ä"),
    (re.compile(r"\\'(?:\{e\}|e)"), "é"),
    (re.compile(r"\\'(?:\{o\}|o)"), "ó"),
    (re.compile(r"\\'(?:\{a\}|a)"), "á"),
    (re.compile(r"\\'(?:\{i\}|i|\\i)"), "í"),
    (re.compile(r"\\'(?:\{u\}|u)"), "ú"),
    (re.compile(r"\\`(?:\{e\}|e)"), "è"),
    (re.compile(r"\\`(?:\{a\}|a)"), "à"),
    (re.compile(r"\\~(?:\{n\}|n)"), "ñ"),
    (re.compile(r"\\c\{c\}"), "ç"),
]

_WRAP_MACRO_RE = re.compile(
    r"\\(?:textbf|textit|emph|texttt|textrm|textsf|textsc|text|mathrm|mathbf|mathit|num|SI|underline|mbox)\s*\{"
)
_TABLE_RULE_MACRO_RE = re.compile(
    r"\\(?:hline|toprule|midrule|bottomrule|cline\{[^}]*\}|cmidrule(?:\([^)]*\))?\{[^}]*\}|"
    r"addlinespace(?:\[[^\]]*\])?|vspace\{[^}]*\}|centering|small|footnotesize|scriptsize|tiny|"
    r"renewcommand\{[^}]*\}\{[^}]*\}|setlength\{[^}]*\}\{[^}]*\})"
)
_ROW_COLOR_RE = re.compile(r"\\(?:rowcolor|cellcolor)(?:\[[^\]]*\])?\{[^}]*\}")
_MULTICOL_RE = re.compile(r"^\s*\\multicolumn\s*\{(\d+)\}\s*\{[^}]*\}\s*\{")
_BIB_ENTRY_START_RE = re.compile(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,")
_BIB_FIELD_RE = re.compile(r"([A-Za-z][A-Za-z0-9_\-]*)\s*=\s*")
_BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\s*\{([^}]+)\}")
_YEAR_SUFFIX_BIB_RE = re.compile(r"(19\d{2}|20[0-3]\d)([a-z])?")
_ARXIV_ID_RE = re.compile(r"(\d{4}\.\d{4,5}(?:v\d+)?)")
_DOI_IN_TEXT_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", re.IGNORECASE)
_TABLE_PREFIX_BEFORE_REF_RE = re.compile(r"(?:Tables?|Tabs?\.|表)\s*~?\s*$", re.IGNORECASE)
_FIG_PREFIX_BEFORE_REF_RE = re.compile(r"(?:Figures?|Figs?\.|图)\s*~?\s*$", re.IGNORECASE)


def _strip_comments(raw: str) -> str:
    return "\n".join(_COMMENT_RE.sub("", line) for line in raw.splitlines())


def _extract_braced_arg(text: str, brace_pos: int) -> tuple[str, int] | None:
    """Given index of '{', return (inner_content, index_after_closing_brace)."""
    if brace_pos >= len(text) or text[brace_pos] != "{":
        return None
    depth = 0
    i = brace_pos
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return (text[brace_pos + 1 : i], i + 1)
        i += 1
    return None


def _expand_includes(
    raw: str,
    base_dir: Path | None,
    *,
    root_dir: Path | None = None,
    visited: set[Path] | None = None,
    depth: int = 0,
) -> str:
    if base_dir is None or depth >= 8:
        return raw
    root = (root_dir if root_dir is not None else base_dir).resolve()
    seen = visited if visited is not None else set()

    def repl(m: re.Match[str]) -> str:
        rel = m.group(1).strip()
        if not rel:
            return ""
        cand = (base_dir / rel)
        if not cand.suffix:
            cand = cand.with_suffix(".tex")
        try:
            resolved = cand.resolve()
        except OSError:
            return ""
        if not resolved.is_relative_to(root):
            return ""
        if not resolved.exists() or not resolved.is_file() or resolved in seen:
            return ""
        seen.add(resolved)
        try:
            included = _strip_comments(resolved.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            return ""
        return _expand_includes(included, resolved.parent, root_dir=root, visited=seen, depth=depth + 1)

    return _INPUT_RE.sub(repl, raw)


def _decode_diacritics(text: str) -> str:
    out = text
    for rx, ch in _DIACRITIC_PATTERNS:
        out = rx.sub(ch, out)
    return out


def _replace_todo_macros(text: str) -> str:
    out: list[str] = []
    pos = 0
    for m in _TODO_CMD_RE.finditer(text):
        out.append(text[pos : m.start()])
        res = _extract_braced_arg(text, m.end() - 1)
        if res is None:
            out.append(m.group(0))
            pos = m.end()
        else:
            inner, after = res
            out.append(f"[TODO: {inner.strip()}]")
            pos = after
    out.append(text[pos:])
    return "".join(out)


def _unwrap_formatting_macros(text: str) -> str:
    cur = text
    for _ in range(4):
        out: list[str] = []
        pos = 0
        changed = False
        for m in _WRAP_MACRO_RE.finditer(cur):
            res = _extract_braced_arg(cur, m.end() - 1)
            if res is None:
                continue
            inner, after = res
            out.append(cur[pos : m.start()])
            out.append(inner)
            pos = after
            changed = True
        out.append(cur[pos:])
        cur = "".join(out)
        if not changed:
            break
    return cur


def _clean_latex_inline(text: str) -> str:
    out = _replace_todo_macros(text)
    out = _decode_diacritics(out)
    out = _unwrap_formatting_macros(out)
    out = out.replace(r"\%", "%").replace(r"\$", "$").replace(r"\&", "&").replace(r"\_", "_")
    out = out.replace("~", " ").replace("---", "—").replace("--", "–")
    out = out.replace("``", '"').replace("''", '"')
    out = re.sub(r"\\(?:noindent|quad|qquad|hfill|smallskip|medskip|bigskip)\b", " ", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def _clean_latex_cell(text: str) -> str:
    out = _ROW_COLOR_RE.sub("", text)
    out = _TABLE_RULE_MACRO_RE.sub("", out)
    out = _clean_latex_inline(out)
    # Normalize math-mode numbers with superscript stars: "$0.452^{***}$" -> "0.452***"
    out = re.sub(r"\$\s*([+\-]?\d+(?:\.\d+)?)\s*\^\s*\{?\s*(\*{1,3})\s*\}?\s*\$", r"\1\2", out)
    out = re.sub(r"\$\s*([+\-<>]=?\s*\d+(?:\.\d+)?%?)\s*\$", r"\1", out)
    out = re.sub(r"([+\-]?\d+(?:\.\d+)?)\s*\^\s*\{?\s*(\*{1,3})\s*\}?", r"\1\2", out)
    out = out.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", out).strip()


def _extract_caption(body: str) -> str | None:
    m = _CAPTION_CMD_RE.search(body)
    if not m:
        return None
    res = _extract_braced_arg(body, m.end() - 1)
    if res is None:
        return None
    return _clean_latex_inline(res[0])


def _split_top_level(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    n = len(text)
    sep_len = len(sep)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and sep != "\\\\":
            buf.append(text[i : i + 2])
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
        if depth == 0 and text.startswith(sep, i):
            parts.append("".join(buf))
            buf = []
            i += sep_len
            continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return parts


def _parse_latex_table(
    body: str,
    table_index: int,
    *,
    table_id: str,
    paragraph_index: int,
    section_path: list[str],
) -> tuple[TableIR, str | None]:
    raw_cap = _extract_caption(body)
    caption = f"Table {table_id}: {raw_cap}" if raw_cap else None
    m_lbl = _LABEL_RE.search(body)
    label = m_lbl.group(1).strip() if m_lbl else None

    note_parts: list[str] = []
    m_notes = re.search(r"\\begin\{tablenotes\}(.*?)\\end\{tablenotes\}", body, re.DOTALL)
    if m_notes:
        nt = re.sub(r"\\item(?:\[[^\]]*\])?", " ", m_notes.group(1))
        note_parts.append(_clean_latex_inline(nt))
    for ln in body.splitlines():
        clean_ln = _clean_latex_inline(ln)
        if re.match(r"^(?:Notes?|Note|Source|Sources|Legend|注|说明)\s*[:：]", clean_ln, re.IGNORECASE):
            note_parts.append(clean_ln)
    note = "\n".join(note_parts).strip() or None

    m_tab = _TABULAR_RE.search(body)
    headers: list[list[str]] = []
    rows: list[list[CellIR]] = []
    style_meta = TableStyleMeta()

    if m_tab:
        colspec = m_tab.group("colspec")
        tab_body = m_tab.group("body")
        has_v = "|" in colspec
        shaded_cells = len(_ROW_COLOR_RE.findall(tab_body))

        raw_row_chunks = _split_top_level(tab_body, "\\\\")
        parsed_rows: list[list[CellIR]] = []
        split_at: int | None = None
        v_border_cells = 0

        for chunk in raw_row_chunks:
            if split_at is None and parsed_rows and (r"\midrule" in chunk or r"\hline" in chunk):
                split_at = len(parsed_rows)
            stripped = _TABLE_RULE_MACRO_RE.sub("", chunk).strip()
            if not stripped:
                continue
            cell_chunks = _split_top_level(stripped, "&")
            row_cells: list[CellIR] = []
            col_cursor = 0
            r_idx = len(parsed_rows)
            for c_raw in cell_chunks:
                m_mc = _MULTICOL_RE.match(c_raw)
                if m_mc:
                    span = max(1, int(m_mc.group(1)))
                    res = _extract_braced_arg(c_raw, m_mc.end() - 1)
                    c_txt = _clean_latex_cell(res[0]) if res else _clean_latex_cell(c_raw)
                else:
                    span = 1
                    c_txt = _clean_latex_cell(c_raw)
                if has_v:
                    v_border_cells += 1
                row_cells.append(
                    CellIR(
                        text=c_txt,
                        row_index=r_idx,
                        col_index=col_cursor,
                        col_span=span,
                        has_left_border=has_v,
                        has_right_border=has_v,
                    )
                )
                for off in range(1, span):
                    row_cells.append(
                        CellIR(
                            text=c_txt,
                            row_index=r_idx,
                            col_index=col_cursor + off,
                            col_span=1,
                            is_merged_continuation=True,
                        )
                    )
                col_cursor += span
            if any(c.text for c in row_cells):
                parsed_rows.append(row_cells)

        if parsed_rows:
            hdr_n = split_at if (split_at is not None and 1 <= split_at < len(parsed_rows)) else 1
            headers = [[c.text for c in r] for r in parsed_rows[:hdr_n]]
            rows = parsed_rows[hdr_n:]
            for b_idx, r in enumerate(rows):
                for c in r:
                    c.row_index = b_idx

        style_meta = TableStyleMeta(
            has_vertical_borders=has_v,
            vertical_border_cells=v_border_cells if has_v else 0,
            shaded_cells=shaded_cells,
            shading_colors=["LATEX"] if shaded_cells > 0 else [],
        )

    return (
        TableIR(
            index=table_index,
            table_id=table_id,
            caption=caption,
            note=note,
            headers=headers,
            rows=rows,
            style_meta=style_meta,
            paragraph_index=paragraph_index,
            section_path=list(section_path),
        ),
        label,
    )


def _strip_bib_braces(val: str) -> str:
    out = val.strip()
    out = _decode_diacritics(out)
    out = out.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", out).strip()


def _parse_bib_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    i = 0
    n = len(body)
    while i < n:
        m = _BIB_FIELD_RE.search(body, i)
        if not m:
            break
        key = m.group(1).lower()
        val_start = m.end()
        while val_start < n and body[val_start].isspace():
            val_start += 1
        if val_start >= n:
            break
        ch = body[val_start]
        if ch == "{":
            res = _extract_braced_arg(body, val_start)
            if res is None:
                break
            fields[key] = res[0]
            i = res[1]
        elif ch == '"':
            j = val_start + 1
            while j < n:
                if body[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if body[j] == '"':
                    break
                j += 1
            fields[key] = body[val_start + 1 : j]
            i = j + 1
        else:
            j = val_start
            while j < n and body[j] not in ",\n\r":
                j += 1
            fields[key] = body[val_start:j].strip()
            i = j + 1
    return fields


def parse_bibtex_text(raw: str, *, start_index: int = 0) -> list[ReferenceIR]:
    """Parse a BibTeX (.bib) string into ReferenceIR entries."""
    refs: list[ReferenceIR] = []
    pos = 0
    idx = start_index
    while pos < len(raw):
        m = _BIB_ENTRY_START_RE.search(raw, pos)
        if not m:
            break
        entry_type = m.group(1).lower()
        cite_key = m.group(2).strip()
        brace_open = raw.find("{", m.start())
        res = _extract_braced_arg(raw, brace_open)
        if res is None:
            pos = m.end()
            continue
        inner, after = res
        pos = after
        if entry_type in {"comment", "preamble", "string"}:
            continue
        comma_pos = inner.find(",")
        fields = _parse_bib_fields(inner[comma_pos + 1 :]) if comma_pos != -1 else {}

        author = _strip_bib_braces(fields.get("author", ""))
        title = _strip_bib_braces(fields.get("title", "")) or None
        venue = _strip_bib_braces(fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or "")
        year_raw = _strip_bib_braces(fields.get("year", ""))
        year: int | None = None
        year_suffix: str | None = None
        m_yr = _YEAR_SUFFIX_BIB_RE.search(year_raw)
        if m_yr:
            year = int(m_yr.group(1))
            if m_yr.group(2):
                year_suffix = m_yr.group(2).lower()

        doi = _strip_bib_braces(fields.get("doi", "")) or None
        if doi:
            m_doi = _DOI_IN_TEXT_RE.search(doi)
            doi = m_doi.group(1).rstrip(".,;)") if m_doi else doi

        arxiv_id: str | None = None
        eprint = _strip_bib_braces(fields.get("eprint", ""))
        archive_prefix = _strip_bib_braces(fields.get("archiveprefix", "")).lower()
        if eprint and ("arxiv" in archive_prefix or _ARXIV_ID_RE.fullmatch(eprint)):
            m_ax = _ARXIV_ID_RE.search(eprint)
            arxiv_id = m_ax.group(1) if m_ax else None

        year_disp = f"{year}{year_suffix or ''}" if year is not None else ""
        parts = []
        if author:
            parts.append(author)
        if year_disp:
            parts.append(f"({year_disp})")
        head = " ".join(parts)
        raw_parts = [p for p in (head, title or "", venue) if p]
        raw_text = ". ".join(raw_parts).strip() or f"{cite_key}"

        zh_count = sum(1 for ch in raw_text if "\u4e00" <= ch <= "\u9fff")
        refs.append(
            ReferenceIR(
                index=idx,
                raw_text=raw_text,
                cite_key=cite_key,
                doi=doi,
                arxiv_id=arxiv_id,
                year=year,
                year_suffix=year_suffix,
                authors=[author] if author else [],
                title_guess=title,
                lang="zh" if zh_count >= 4 else "en",
                paragraph_index=None,
            )
        )
        idx += 1
    return refs


def _parse_thebibliography(body: str, *, start_index: int = 0) -> list[ReferenceIR]:
    refs: list[ReferenceIR] = []
    matches = list(_BIBITEM_RE.finditer(body))
    for i, m in enumerate(matches):
        key = m.group(1).strip()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        entry_txt = _clean_latex_inline(body[m.end() : end])
        if not entry_txt:
            continue
        ref = parse_reference_entry(start_index + len(refs), entry_txt, paragraph_index=None)
        ref.cite_key = key
        refs.append(ref)
    return refs


def _discover_bib_texts(full_tex: str, base_dir: Path | None) -> tuple[list[str], list[str]]:
    if base_dir is None:
        return ([], [])
    root = base_dir.resolve()
    bib_texts: list[str] = []
    bib_sources: list[str] = []
    loaded: set[Path] = set()

    for m in _BIB_CMD_RE.finditer(full_tex):
        for raw_name in m.group(1).split(","):
            name = raw_name.strip()
            if not name:
                continue
            cand = base_dir / name
            if not cand.suffix:
                cand = cand.with_suffix(".bib")
            try:
                res = cand.resolve()
            except OSError:
                continue
            if not res.is_relative_to(root):
                continue
            if res.exists() and res.is_file() and res not in loaded:
                loaded.add(res)
                bib_texts.append(res.read_text(encoding="utf-8-sig", errors="replace"))
                bib_sources.append(str(res))

    if not bib_texts and _CITE_CMD_RE.search(full_tex):
        for cand in sorted(base_dir.glob("*.bib")):
            try:
                res = cand.resolve()
            except OSError:
                continue
            if not res.is_relative_to(root):
                continue
            if res not in loaded:
                loaded.add(res)
                bib_texts.append(res.read_text(encoding="utf-8-sig", errors="replace"))
                bib_sources.append(str(res))
    return (bib_texts, bib_sources)


def parse_latex(path: str | Path, *, extra_bib_texts: list[str] | None = None) -> DocumentIR:
    """Parse a .tex file (expanding \\input/\\include and companion .bib files) into DocumentIR."""
    p = Path(path)
    raw = p.read_text(encoding="utf-8-sig", errors="replace")
    return parse_latex_text(
        raw,
        source_path=str(p),
        base_dir=p.parent,
        extra_bib_texts=extra_bib_texts,
    )


def parse_latex_text(
    raw: str,
    *,
    source_path: str = "<memory>.tex",
    base_dir: Path | None = None,
    extra_bib_texts: list[str] | None = None,
) -> DocumentIR:
    """Parse LaTeX text directly into DocumentIR."""
    suppressed_rules: list[str] = []
    for m_ig in _IGNORE_TEX_RE.finditer(raw):
        for tok in m_ig.group(1).split(","):
            t = tok.strip().upper()
            if t and t not in suppressed_rules:
                suppressed_rules.append(t)
    cleaned_raw = _strip_comments(raw)
    expanded = _expand_includes(cleaned_raw, base_dir)

    m_doc = _DOC_ENV_RE.search(expanded)
    body = m_doc.group(1) if m_doc else expanded

    paragraphs: list[ParagraphIR] = []
    tables: list[TableIR] = []
    figures: list[FigureIR] = []
    references: list[ReferenceIR] = []

    table_labels: dict[str, str] = {}
    figure_labels: dict[str, str] = {}
    cited_keys: dict[str, int] = {}
    unknown_refs: list[dict[str, Any]] = []

    section_stack: list[tuple[int, str]] = []
    in_appendix = False
    t_main_cnt = 0
    t_app_cnt = 0
    f_main_cnt = 0
    f_app_cnt = 0

    def _flush_prose_chunk(chunk: str) -> None:
        nonlocal in_appendix
        if "\\appendix" in chunk:
            in_appendix = True
            chunk = chunk.replace("\\appendix", "")

        # Split by section commands while preserving section order
        pos = 0
        for m_sec in _SECTION_CMD_RE.finditer(chunk):
            before = chunk[pos : m_sec.start()]
            _emit_prose_paragraphs(before)
            res = _extract_braced_arg(chunk, m_sec.end() - 1)
            if res is None:
                pos = m_sec.end()
                continue
            title_raw, after = res
            title = _clean_latex_inline(title_raw)
            lvl = _SECTION_LEVEL[m_sec.group("cmd")]
            while section_stack and section_stack[-1][0] >= lvl:
                section_stack.pop()
            section_stack.append((lvl, title))
            paragraphs.append(
                ParagraphIR(
                    index=len(paragraphs),
                    text=title,
                    heading_level=lvl,
                    section_path=[t for _, t in section_stack],
                )
            )
            pos = after
        _emit_prose_paragraphs(chunk[pos:])

    def _emit_prose_paragraphs(text: str) -> None:
        for block in re.split(r"\n\s*\n+", text):
            raw_b = block.strip()
            if not raw_b:
                continue
            # Drop standalone bibliography commands
            raw_b = _BIB_CMD_RE.sub("", raw_b)
            raw_b = re.sub(r"\\bibliographystyle\s*\{[^}]*\}", "", raw_b)
            raw_b = re.sub(r"\\maketitle\b|\\tableofcontents\b|\\newpage\b|\\clearpage\b", "", raw_b)
            raw_b = raw_b.strip()
            if not raw_b:
                continue
            p_idx = len(paragraphs)

            # Extract \cite*{keys}
            for m_c in _CITE_CMD_RE.finditer(raw_b):
                for key in m_c.group(1).split(","):
                    k = key.strip()
                    if k:
                        cited_keys.setdefault(k, p_idx)
            cleaned_b = _CITE_CMD_RE.sub(" ", raw_b)
            cleaned_b = _clean_latex_inline(cleaned_b)
            if not cleaned_b:
                continue

            paragraphs.append(
                ParagraphIR(
                    index=p_idx,
                    text=cleaned_b,
                    heading_level=None,
                    section_path=[t for _, t in section_stack],
                )
            )

    # Pass 1: Extract floats, code blocks, thebibliography, and prose in document order
    pos = 0
    for m_env in _ENV_BLOCK_RE.finditer(body):
        _flush_prose_chunk(body[pos : m_env.start()])
        env = m_env.group("env")
        env_body = m_env.group("body")
        sec_path = [t for _, t in section_stack]

        if env in {"table", "table*", "sidewaystable"}:
            if in_appendix:
                t_app_cnt += 1
                tid = f"A{t_app_cnt}"
            else:
                t_main_cnt += 1
                tid = str(t_main_cnt)
            tbl, lbl = _parse_latex_table(
                env_body,
                len(tables),
                table_id=tid,
                paragraph_index=max(0, len(paragraphs) - 1),
                section_path=sec_path,
            )
            tables.append(tbl)
            if lbl:
                table_labels[lbl] = tid
        elif env in {"figure", "figure*"}:
            if in_appendix:
                f_app_cnt += 1
                fid = f"A{f_app_cnt}"
            else:
                f_main_cnt += 1
                fid = str(f_main_cnt)
            raw_cap = _extract_caption(env_body)
            cap = f"Figure {fid}: {raw_cap}" if raw_cap else f"Figure {fid}"
            p_idx = len(paragraphs)
            paragraphs.append(
                ParagraphIR(
                    index=p_idx,
                    text=cap,
                    section_path=sec_path,
                )
            )
            figures.append(
                FigureIR(
                    index=len(figures),
                    figure_id=fid,
                    caption=cap,
                    paragraph_index=p_idx,
                    section_path=sec_path,
                )
            )
            m_lbl = _LABEL_RE.search(env_body)
            if m_lbl:
                figure_labels[m_lbl.group(1).strip()] = fid
        elif env in {"verbatim", "lstlisting", "minted"}:
            paragraphs.append(
                ParagraphIR(
                    index=len(paragraphs),
                    text=env_body.strip("\n"),
                    section_path=sec_path,
                    is_code_block=True,
                )
            )
        elif env == "thebibliography":
            references.extend(_parse_thebibliography(env_body, start_index=len(references)))

        pos = m_env.end()
    _flush_prose_chunk(body[pos:])

    # Pass 2: Resolve \ref/\autoref/\cref labels across all prose paragraphs
    for p in paragraphs:
        if p.is_code_block or p.heading_level is not None:
            continue

        def _ref_repl(m: re.Match[str], p_cur: ParagraphIR = p) -> str:
            cmd = m.group("cmd")
            lbl = m.group(2).strip()
            before = p_cur.text[max(0, m.start() - 16) : m.start()]
            if lbl in table_labels:
                tid = table_labels[lbl]
                if cmd in {"autoref", "cref", "Cref"} and not _TABLE_PREFIX_BEFORE_REF_RE.search(before):
                    return f"Table {tid}"
                return tid
            if lbl in figure_labels:
                fid = figure_labels[lbl]
                if cmd in {"autoref", "cref", "Cref"} and not _FIG_PREFIX_BEFORE_REF_RE.search(before):
                    return f"Figure {fid}"
                return fid
            # Check for dangling table/figure label
            is_fig = lbl.lower().startswith(("fig:", "figure:")) or bool(_FIG_PREFIX_BEFORE_REF_RE.search(before))
            is_tab = lbl.lower().startswith(("tab:", "tbl:", "table:")) or bool(_TABLE_PREFIX_BEFORE_REF_RE.search(before))
            if is_fig or is_tab:
                unknown_refs.append(
                    {
                        "label": lbl,
                        "kind": "Figure" if is_fig else "Table",
                        "paragraph_index": p_cur.index,
                        "quoted_text": p_cur.text[:160],
                    }
                )
            return lbl

        p.text = _REF_CMD_RE.sub(_ref_repl, p.text)

    # Load companion .bib files + any explicit extra_bib_texts
    bib_texts, bib_sources = _discover_bib_texts(expanded, base_dir)
    if extra_bib_texts:
        bib_texts.extend(extra_bib_texts)
    for bt in bib_texts:
        references.extend(parse_bibtex_text(bt, start_index=len(references)))

    lang_hint = detect_language_hint([p.text for p in paragraphs if not p.is_code_block])
    return DocumentIR(
        source_path=source_path,
        doc_type="latex",
        language_hint=lang_hint,
        paragraphs=paragraphs,
        tables=tables,
        figures=figures,
        references=references,
        metadata={
            "latex_table_labels": table_labels,
            "latex_figure_labels": figure_labels,
            "latex_unknown_refs": unknown_refs,
            "latex_cited_keys": cited_keys,
            "latex_bib_sources": bib_sources,
            "suppressed_rules": suppressed_rules,
        },
    )


__all__ = ["parse_bibtex_text", "parse_latex", "parse_latex_text"]
