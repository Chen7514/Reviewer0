"""Engine 4: Pre-submission formatting & document hygiene (STYLE-001 .. STYLE-005)."""

from __future__ import annotations

import re
from collections import Counter

from reviewer0.engines.base import AuditContext
from reviewer0.extractors.numbers import mask_noise_spans
from reviewer0.models import Finding, Location, ParagraphIR, Severity

NEUTRAL_DARK_COLORS = {
    "000000",
    "0D0D0D",
    "111111",
    "1A1A1A",
    "222222",
    "262626",
    "333333",
    "3B3838",
    "404040",
    "444444",
    "595959",
}

PLACEHOLDER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("TBD/TODO/FIXME", re.compile(r"\b(?:TBD|TODO|FIXME|XXX|TBA)\b")),
    (
        "Chinese placeholder",
        re.compile(r"(?:待补充|待定|待完善|待填写|此处待补|\[此处插图\]|【此处插图】|\[待补\]|【(?:待补充|待定|待完善|待填写)】)"),
    ),
    (
        "LaTeX unresolved ref",
        re.compile(
            r"(?:\[\?\]|\b(?:Table|Tab\.|Figure|Fig\.|Section|Sec\.|Eq\.|Equation)\s*\?\?|"
            r"\[(?:CITATION\s+NEEDED|CITE|REF|INSERT[^\]]{0,30})\])",
            re.IGNORECASE,
        ),
    ),
    (
        "Broken Word field",
        re.compile(
            r"(?:Error!\s*Reference\s+source\s+not\s+found\.?|Error!\s*Bookmark\s+not\s+defined\.?|"
            r"错误[!！]\s*未找到引用源[。.]?|错误[!！]\s*未定义书签[。.]?)",
            re.IGNORECASE,
        ),
    ),
]

SECTION_NUM_PREFIX_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)(?:\s+|、|\.)\s*\S+")
ASCII_PUNCT_IN_ZH_RE = re.compile(r"([\u4e00-\u9fff])([,.])([\u4e00-\u9fff])")
LIST_MARKER_RE = re.compile(r"^\s*(?:\d+|[a-zA-Z]|[一二三四五六七八九十]+)\s*[\)）]\s+")


class HygieneEngine:
    name = "hygiene"

    def run(self, ctx: AuditContext) -> list[Finding]:
        findings: list[Finding] = []
        findings.extend(self._check_docx_draft_styling(ctx))
        findings.extend(self._check_three_line_tables(ctx))
        findings.extend(self._check_placeholders(ctx))
        findings.extend(self._check_headings(ctx))
        findings.extend(self._check_punctuation_and_brackets(ctx))
        return findings

    def _p_loc(self, p: ParagraphIR, src: str) -> Location:
        return Location(
            source_file=src,
            paragraph_index=p.index,
            section=" > ".join(p.section_path) if p.section_path else None,
        )

    def _check_docx_draft_styling(self, ctx: AuditContext) -> list[Finding]:
        """STYLE-001: Residual draft colored text, highlights, tracked changes, and comments."""
        doc = ctx.document
        if doc.doc_type != "docx":
            return []

        findings: list[Finding] = []
        src = doc.source_path

        # Compute body-text font color frequency to exempt uniform document theme color (>60%)
        body_color_counts: Counter[str] = Counter()
        total_body_runs = 0
        for p in doc.paragraphs:
            if p.heading_level is not None:
                continue
            for r in p.runs_meta:
                if r.is_hyperlink or not r.text.strip():
                    continue
                total_body_runs += 1
                body_color_counts[r.font_color or "AUTO"] += 1

        dominant_theme_color: str | None = None
        if total_body_runs >= 5:
            top_color, top_cnt = body_color_counts.most_common(1)[0]
            if top_color != "AUTO" and (top_cnt / total_body_runs) >= 0.60:
                dominant_theme_color = top_color

        for p in doc.paragraphs:
            has_tracked = False
            has_comment = False
            highlights: list[str] = []
            anomalous_colors: list[tuple[str, str]] = []

            for r in p.runs_meta:
                if r.is_tracked_insert or r.is_tracked_delete:
                    has_tracked = True
                if r.has_comment_ref:
                    has_comment = True
                if r.highlight_color and r.text.strip():
                    highlights.append(r.highlight_color)
                if r.shading_fill and r.text.strip() and p.heading_level is None:
                    highlights.append(f"shd:#{r.shading_fill}")

                if (
                    p.heading_level is None
                    and not r.is_hyperlink
                    and r.font_color
                    and r.text.strip()
                    and r.font_color not in NEUTRAL_DARK_COLORS
                    and r.font_color != dominant_theme_color
                ):
                    anomalous_colors.append((r.font_color, r.text.strip()[:40]))

            if has_tracked:
                findings.append(
                    Finding(
                        rule_id="STYLE-001",
                        engine="hygiene",
                        severity=Severity.CRITICAL,
                        title="Unaccepted Word tracked changes detected",
                        message=f"Paragraph P{p.index + 1} contains unaccepted tracked insertions or deletions.",
                        location=self._p_loc(p, src),
                        evidence={"quoted_text": p.text[:120]},
                        suggestion="Accept or reject all Word Track Changes before final submission.",
                    )
                )
            if has_comment:
                findings.append(
                    Finding(
                        rule_id="STYLE-001",
                        engine="hygiene",
                        severity=Severity.WARNING,
                        title="Unresolved Word comment reference",
                        message=f"Paragraph P{p.index + 1} still has an attached Word review comment.",
                        location=self._p_loc(p, src),
                        evidence={"quoted_text": p.text[:120]},
                        suggestion="Resolve and delete all draft comments prior to export.",
                    )
                )
            if highlights:
                findings.append(
                    Finding(
                        rule_id="STYLE-001",
                        engine="hygiene",
                        severity=Severity.WARNING,
                        title="Residual draft highlight / background shading",
                        message=(
                            f"Paragraph P{p.index + 1} contains leftover text highlight/shading "
                            f"({', '.join(sorted(set(highlights)))})."
                        ),
                        location=self._p_loc(p, src),
                        evidence={"highlights": sorted(set(highlights)), "quoted_text": p.text[:120]},
                        suggestion="Clear draft highlight and shading colors from body text.",
                    )
                )
            if anomalous_colors:
                uniq_colors = sorted({f"#{c}" for c, _ in anomalous_colors})
                sample_txt = anomalous_colors[0][1]
                findings.append(
                    Finding(
                        rule_id="STYLE-001",
                        engine="hygiene",
                        severity=Severity.WARNING,
                        title="Residual colored draft text in body paragraph",
                        message=(
                            f"Paragraph P{p.index + 1} contains non-black colored body text "
                            f"({', '.join(uniq_colors)}), e.g. '{sample_txt}'."
                        ),
                        location=self._p_loc(p, src),
                        evidence={"colors": uniq_colors, "quoted_text": p.text[:120]},
                        suggestion="Reset body text color to pure black/automatic before submission.",
                    )
                )
        return findings

    def _check_three_line_tables(self, ctx: AuditContext) -> list[Finding]:
        """STYLE-002: Academic three-line table compliance (active only in academic profile)."""
        if ctx.document.doc_type not in {"docx", "latex"} or ctx.profile != "academic":
            return []

        findings: list[Finding] = []
        src = ctx.document.source_path
        for tbl in ctx.document.tables:
            issues: list[str] = []
            if tbl.style_meta.has_vertical_borders:
                issues.append(f"vertical borders ({tbl.style_meta.vertical_border_cells} cells)")
            if tbl.style_meta.shaded_cells > 0:
                colors = ", ".join(f"#{c}" for c in tbl.style_meta.shading_colors[:4])
                issues.append(f"colored cell shading ({tbl.style_meta.shaded_cells} cells: {colors})")
            if issues:
                findings.append(
                    Finding(
                        rule_id="STYLE-002",
                        engine="hygiene",
                        severity=Severity.WARNING,
                        title="Non-standard academic three-line table",
                        message=(
                            f"Table #{tbl.index + 1} ({tbl.caption or 'untitled'}) violates three-line "
                            f"academic table rules: {'; '.join(issues)}."
                        ),
                        location=Location(
                            source_file=src,
                            paragraph_index=tbl.paragraph_index,
                            table_index=tbl.index,
                            section=" > ".join(tbl.section_path) if tbl.section_path else None,
                        ),
                        evidence={
                            "caption": tbl.caption,
                            "vertical_border_cells": tbl.style_meta.vertical_border_cells,
                            "shaded_cells": tbl.style_meta.shaded_cells,
                            "shading_colors": tbl.style_meta.shading_colors,
                        },
                        suggestion="Remove vertical borders and cell shading to conform to academic three-line style.",
                    )
                )
        return findings

    def _check_placeholders(self, ctx: AuditContext) -> list[Finding]:
        """STYLE-003: Residual placeholders and broken Word cross-reference fields."""
        findings: list[Finding] = []
        src = ctx.document.source_path

        for p in ctx.document.paragraphs:
            if p.is_code_block or not p.text.strip():
                continue
            for label, pattern in PLACEHOLDER_PATTERNS:
                m = pattern.search(p.text)
                if m:
                    findings.append(
                        Finding(
                            rule_id="STYLE-003",
                            engine="hygiene",
                            severity=Severity.CRITICAL,
                            title=f"Residual placeholder / broken field ({label})",
                            message=f"Found '{m.group(0)}' in paragraph P{p.index + 1}.",
                            location=self._p_loc(p, src),
                            evidence={"matched": m.group(0), "quoted_text": p.text[:140]},
                            suggestion=f"Replace or resolve '{m.group(0)}' before finalizing the document.",
                        )
                    )
                    break

        # Also scan table cells for leftover placeholders
        for tbl in ctx.document.tables:
            for r_idx, row in enumerate(tbl.rows):
                for c_idx, cell in enumerate(row):
                    for label, pattern in PLACEHOLDER_PATTERNS:
                        m = pattern.search(cell.text)
                        if m:
                            findings.append(
                                Finding(
                                    rule_id="STYLE-003",
                                    engine="hygiene",
                                    severity=Severity.CRITICAL,
                                    title=f"Residual placeholder in table cell ({label})",
                                    message=f"Table #{tbl.index + 1} (R{r_idx + 1}, C{c_idx + 1}) contains '{m.group(0)}'.",
                                    location=Location(
                                        source_file=src,
                                        paragraph_index=tbl.paragraph_index,
                                        table_index=tbl.index,
                                        row=r_idx,
                                        col=c_idx,
                                        section=" > ".join(tbl.section_path) if tbl.section_path else None,
                                    ),
                                    evidence={"matched": m.group(0), "cell_text": cell.text[:100]},
                                    suggestion=f"Fill in or remove placeholder '{m.group(0)}'.",
                                )
                            )
                            break
        return findings

    def _check_headings(self, ctx: AuditContext) -> list[Finding]:
        """STYLE-004: Heading level skips and duplicate numbered section IDs."""
        findings: list[Finding] = []
        src = ctx.document.source_path
        prev_level: int | None = None
        seen_section_ids: dict[str, ParagraphIR] = {}

        for p in ctx.document.paragraphs:
            if p.heading_level is None or not p.text.strip():
                continue
            lvl = p.heading_level
            if prev_level is not None and lvl > prev_level + 1:
                findings.append(
                    Finding(
                        rule_id="STYLE-004",
                        engine="hygiene",
                        severity=Severity.WARNING,
                        title="Heading hierarchy skipped a level",
                        message=f"Heading '{p.text.strip()}' jumps from H{prev_level} directly to H{lvl}.",
                        location=self._p_loc(p, src),
                        evidence={"previous_level": prev_level, "current_level": lvl, "heading": p.text.strip()},
                        suggestion=f"Change heading level from H{lvl} to H{prev_level + 1} or add an intermediate heading.",
                    )
                )
            prev_level = lvl

            m_num = SECTION_NUM_PREFIX_RE.match(p.text.strip())
            if m_num:
                sec_id = m_num.group(1)
                if sec_id in seen_section_ids:
                    prev_p = seen_section_ids[sec_id]
                    findings.append(
                        Finding(
                            rule_id="STYLE-004",
                            engine="hygiene",
                            severity=Severity.WARNING,
                            title="Duplicate numbered section heading",
                            message=(
                                f"Section number '{sec_id}' appears multiple times: "
                                f"'{prev_p.text.strip()}' (P{prev_p.index + 1}) and '{p.text.strip()}' (P{p.index + 1})."
                            ),
                            location=self._p_loc(p, src),
                            evidence={
                                "section_id": sec_id,
                                "first_heading": prev_p.text.strip(),
                                "duplicate_heading": p.text.strip(),
                            },
                            suggestion=f"Renumber duplicate section '{sec_id}'.",
                        )
                    )
                else:
                    seen_section_ids[sec_id] = p
        return findings

    def _check_punctuation_and_brackets(self, ctx: AuditContext) -> list[Finding]:
        """STYLE-005: Unclosed brackets and stray ASCII punctuation inside Chinese sentences."""
        findings: list[Finding] = []
        src = ctx.document.source_path
        bracket_pairs = [("(", ")"), ("（", "）"), ("[", "]"), ("【", "】"), ("「", "」")]

        for p in ctx.document.paragraphs:
            if p.is_code_block or not p.text.strip():
                continue

            # Strip leading and inline enumerated list markers like "1) " or "a) " before bracket balancing
            text_for_brackets = LIST_MARKER_RE.sub("", p.text)
            text_for_brackets = re.sub(r"(?:^|(?<=[\s;；,，:：]))(?:\d{1,2}|[a-zA-Z])\)\s+", "", text_for_brackets)
            text_for_brackets = re.sub(r"`[^`]+`", "", text_for_brackets)
            text_for_brackets = re.sub(r"\$[^$\n]+\$", "", text_for_brackets)
            text_for_brackets = re.sub(r"https?://\S+", "", text_for_brackets)

            unbalanced: list[str] = []
            for opener, closer in bracket_pairs:
                if text_for_brackets.count(opener) != text_for_brackets.count(closer):
                    unbalanced.append(f"{opener}{closer}")

            if unbalanced:
                findings.append(
                    Finding(
                        rule_id="STYLE-005",
                        engine="hygiene",
                        severity=Severity.WARNING,
                        title="Unclosed or mismatched brackets",
                        message=(
                            f"Paragraph P{p.index + 1} has unbalanced brackets ({', '.join(unbalanced)})."
                        ),
                        location=self._p_loc(p, src),
                        evidence={"unbalanced": unbalanced, "quoted_text": p.text[:140]},
                        suggestion=f"Check and pair all {', '.join(unbalanced)} brackets in P{p.index + 1}.",
                    )
                )

            masked = mask_noise_spans(p.text)
            m_punct = ASCII_PUNCT_IN_ZH_RE.search(masked)
            if m_punct:
                findings.append(
                    Finding(
                        rule_id="STYLE-005",
                        engine="hygiene",
                        severity=Severity.INFO,
                        title="Mixed ASCII punctuation inside Chinese sentence",
                        message=(
                            f"Found ASCII '{m_punct.group(2)}' between Chinese characters "
                            f"('{m_punct.group(0)}') in P{p.index + 1}."
                        ),
                        location=self._p_loc(p, src),
                        evidence={"snippet": m_punct.group(0), "quoted_text": p.text[:140]},
                        suggestion="Use full-width Chinese punctuation (，/。) inside Chinese prose.",
                    )
                )
        return findings
