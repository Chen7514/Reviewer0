"""Engine 3: Cross-references & citation integrity (CITE-001 .. CITE-006)."""

from __future__ import annotations

import contextlib
import datetime
import http.client
import json
import os
import re
import sqlite3
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from reviewer0 import __version__
from reviewer0.engines.base import AuditContext
from reviewer0.models import DocumentIR, Finding, Location, ParagraphIR, ReferenceIR, Severity
from reviewer0.parsers import is_references_heading

# Cross-reference extraction patterns (EN + ZH, supports appendix prefixes like A1 and ranges like 1–3)
TABLE_BODY_REF_RE = re.compile(
    r"(?:\b(?:Tables?|Tabs?\.)\s*(?P<en>[A-Z]?\d+(?:\.\d+)?(?:\s*(?:[-–—]|,|and|&)\s*[A-Z]?\d+(?:\.\d+)?)*)\b)"
    r"|(?:表\s*(?P<zh>[A-Z]?\d+(?:[-.]\d+)?(?:\s*[–—]\s*[A-Z]?\d+(?:[-.]\d+)?)?))",
    re.IGNORECASE,
)
FIG_BODY_REF_RE = re.compile(
    r"(?:\b(?:Figures?|Figs?\.)\s*(?P<en>[A-Z]?\d+(?:\.\d+)?(?:\s*(?:[-–—]|,|and|&)\s*[A-Z]?\d+(?:\.\d+)?)*)\b)"
    r"|(?:图\s*(?P<zh>[A-Z]?\d+(?:[-.]\d+)?(?:\s*[–—]\s*[A-Z]?\d+(?:[-.]\d+)?)?))",
    re.IGNORECASE,
)
FLOAT_ID_TOKEN_RE = re.compile(r"[A-Z]?\d+(?:[-.]\d+)?", re.IGNORECASE)
_FLOAT_RANGE_RE = re.compile(r"^(\d+)\s*[-–—]\s*(\d+)$")

# Masking before citation scanning
INLINE_CODE_RE = re.compile(r"`[^`]+`")
INLINE_MATH_RE = re.compile(r"\$[^$\n]+\$")
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)

# Numeric bracket citations: [1], [1, 3], [2-5], [1, 3–5] — must NOT follow identifier char (avoids arr[1])
NUMERIC_CITE_RE = re.compile(
    r"(?<![A-Za-z0-9_)\]])\[\s*(\d{1,3}(?:\s*[-–—]\s*\d{1,3})?(?:\s*[,，;；]\s*\d{1,3}(?:\s*[-–—]\s*\d{1,3})?)*)\s*\]"
)

# Latin-Extended & compound surname building blocks (supports Künsch, López de Prado, Di Maggio, van der Vaart)
_UPPER_LATIN = r"A-Z\u00c0-\u00d6\u00d8-\u00de"
_WORD_LATIN = r"A-Za-z\u00c0-\u024f'\-"
_SURNAME_PARTICLE = r"(?:(?:de|da|di|du|del|della|van|von|la|le|der|den|dos|das|ter)\s+)"
_SURNAME_PAT = rf"[{_UPPER_LATIN}][{_WORD_LATIN}]+(?:\s+{_SURNAME_PARTICLE}+[{_UPPER_LATIN}][{_WORD_LATIN}]+)?"
_YEAR_SPEC_PAT = r"(?:19\d{2}|20[0-3]\d)[a-z]?(?:\s*[,，]\s*(?:(?:19\d{2}|20[0-3]\d)[a-z]?|[a-z](?![A-Za-z])))*"

# Author-Year parenthetical & narrative citations (EN + ZH, supports ASCII () and full-width （）)
EN_PAREN_CITE_RE = re.compile(
    r"[(\uff08]([^()\uff08\uff09\n]{3,200}?(?:19\d{2}|20[0-3]\d)[a-z]?[^()\uff08\uff09\n]{0,60})[)\uff09]"
)
EN_AUTHOR_YEAR_ITEM_RE = re.compile(
    r"(?:^|[;；]\s*)(?:(?:see(?:\s+also)?|also\s+see|e\.g\.|cf\.)\s+|(?:另见|参见|详见|见|如|例如|参考|引自)\s*)?"
    rf"(?P<first>{_SURNAME_PAT})"
    rf"(?:\s+(?P<etal>et\s+al\.?|等)|\s*(?:&|and|与|和)\s*(?P<second>{_SURNAME_PAT})"
    rf"|(?:[、,]\s*{_SURNAME_PAT}\s*)+(?:&|and|与|和)\s*{_SURNAME_PAT})?"
    rf"[,，]?\s*(?P<years>{_YEAR_SPEC_PAT})"
)
EN_NARRATIVE_CITE_RE = re.compile(
    rf"(?<![{_WORD_LATIN}])(?P<first>{_SURNAME_PAT})"
    rf"(?:\s+(?P<etal>et\s+al\.?|等)|\s*(?:&|and|与|和)\s*(?P<second>{_SURNAME_PAT})"
    rf"|(?:[、,]\s*{_SURNAME_PAT}\s*)+(?:&|and|与|和)\s*{_SURNAME_PAT})?"
    rf"\s*[(\uff08]\s*(?P<years>{_YEAR_SPEC_PAT})\s*[)\uff09]"
)
ZH_PAREN_CITE_RE = re.compile(
    r"[（(]\s*([^（）()\n]{3,160}?(?:19\d{2}|20[0-3]\d)[a-z]?[^（）()\n]{0,40})\s*[)）]"
)
ZH_PAREN_ITEM_RE = re.compile(
    r"(?:^|[;；]\s*)(?:(?:另见|参见|详见|见|如|例如|参考|引自)\s*)?"
    rf"(?P<first>[\u4e00-\u9fff]{{2,4}}?)(?P<etal>等|[和与、][\u4e00-\u9fff]{{2,4}})?\s*[,，]\s*(?P<years>{_YEAR_SPEC_PAT})"
)
ZH_NARRATIVE_CITE_RE = re.compile(
    rf"(?P<first>[\u4e00-\u9fff]{{2,6}}?)(?P<etal>等|[和与][\u4e00-\u9fff]{{2,4}})?\s*[（(]\s*(?P<years>{_YEAR_SPEC_PAT})\s*[)）]"
)
ZH_LEAD_PREFIX_RE = re.compile(
    r"^(?:基于|根据|参考|借鉴|按照|沿用|遵循|采用|结合|正如|如同|随着|关于|针对|对于|类似|通过|利用|使用|以及|包括|其中|例如|比如|对比|相比|参照|依照|依据|学者|文献|论文|研究)"
)
ZH_LEAD_SINGLE_CHAR_RE = re.compile(r"^[与和如由及同向对将把被在从以按据像]")
ZH_FIRST_AUTHOR_RE = re.compile(r"^\s*(?:\[\d+\]|\d+\.)?\s*([\u4e00-\u9fff]{2,4})\b")

STOP_AUTHOR_WORDS = {
    "table", "figure", "fig", "section", "chapter", "panel", "model", "january",
    "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "spring", "summer", "autumn", "winter",
    "quarter", "year", "years", "since", "from", "between", "during", "after",
    "before", "period", "sample", "data", "wind", "csmar", "bloomberg", "reuters",
}

HttpFetcher = Callable[[str, float], tuple[int, str]]


def _fold_ascii(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    ).lower()


def _expand_float_ids(raw_ids: str) -> list[str]:
    results: list[str] = []
    for part in re.split(r"\s*(?:,|and|&)\s*", raw_ids, flags=re.IGNORECASE):
        part = part.strip()
        if not part:
            continue
        m_rng = _FLOAT_RANGE_RE.match(part)
        if m_rng:
            lo, hi = int(m_rng.group(1)), int(m_rng.group(2))
            if 1 <= lo <= hi and (hi - lo) <= 15:
                results.extend(str(k) for k in range(lo, hi + 1))
                continue
        results.extend(tok.upper() for tok in FLOAT_ID_TOKEN_RE.findall(part))
    return results


def _expand_year_specs(spec: str) -> list[tuple[int, str | None]]:
    out: list[tuple[int, str | None]] = []
    last_year: int | None = None
    for part in re.split(r"\s*[,，]\s*", spec.strip()):
        part = part.strip()
        if not part:
            continue
        m_full = re.match(r"^(19\d{2}|20[0-3]\d)([a-z])?$", part)
        if m_full:
            last_year = int(m_full.group(1))
            out.append((last_year, m_full.group(2)))
        elif last_year is not None and re.match(r"^[a-z]$", part):
            out.append((last_year, part))
    return out


def _default_http_fetch(url: str, timeout: float = 5.0) -> tuple[int, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"Reviewer0/{__version__} (local deterministic manuscript auditor)",
            "Accept": "application/json, application/xml, text/xml, */*",
            "Connection": "close",
        },
    )
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", 200)
                body = resp.read().decode("utf-8", errors="replace")
                return (int(status), body)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            return (int(exc.code), body)
        except (
            http.client.IncompleteRead,
            http.client.RemoteDisconnected,
            urllib.error.URLError,
            TimeoutError,
            ConnectionResetError,
        ) as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(0.3)
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("HTTP fetch failed")


def _norm_title_tokens(title: str) -> set[str]:
    low = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", " ", title.lower())
    return {
        t
        for t in low.split()
        if len(t) >= 3 or any("\u4e00" <= ch <= "\u9fff" for ch in t)
    }


def _title_similarity(a: str, b: str) -> float:
    ta = _norm_title_tokens(a)
    tb = _norm_title_tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    denom = min(len(ta), len(tb))
    return inter / denom if denom else 0.0


def _norm_title_key(title: str) -> str:
    return re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", "", title.lower())


def _mask_citation_noise(text: str) -> str:
    masked = text
    for rx in (URL_RE, INLINE_CODE_RE, INLINE_MATH_RE):
        masked = rx.sub(lambda m: " " * (m.end() - m.start()), masked)
    return masked


def _expand_numeric_list(spec: str) -> list[str]:
    keys: list[str] = []
    for part in re.split(r"[,，;；]", spec):
        part = part.strip()
        if not part:
            continue
        m_range = re.match(r"^(\d{1,3})\s*[-–—]\s*(\d{1,3})$", part)
        if m_range:
            lo, hi = int(m_range.group(1)), int(m_range.group(2))
            if 1 <= lo <= hi and (hi - lo) <= 30:
                keys.extend(str(k) for k in range(lo, hi + 1))
        elif part.isdigit():
            val = int(part)
            if 1 <= val <= 999:
                keys.append(str(val))
    return keys


def _snippet_around(text: str, start: int, end: int, max_len: int = 160) -> str:
    """Return a snippet centered around [start, end] with ellipses on truncated edges."""
    if len(text) <= max_len:
        return text
    center = (start + end) // 2
    half = max_len // 2
    s = max(0, center - half)
    e = min(len(text), s + max_len)
    if e == len(text):
        s = max(0, e - max_len)
    prefix = "..." if s > 0 else ""
    suffix = "..." if e < len(text) else ""
    return f"{prefix}{text[s:e].strip()}{suffix}"


class _CitationCache:
    """Thread-safe, failure-resilient SQLite cache for online DOI/arXiv/OpenAlex verification."""

    def __init__(self, cache_path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._disabled = False
        try:
            if cache_path is None:
                base = os.environ.get("REVIEWER0_CACHE_DIR")
                cache_dir = Path(base) if base else (Path.home() / ".cache" / "reviewer0")
                cache_dir.mkdir(parents=True, exist_ok=True)
                cache_path = cache_dir / "citations.sqlite"
            else:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.path = cache_path
            self._init_db()
        except (sqlite3.Error, OSError):
            self.path = cache_path or Path("citations.sqlite")
            self._disabled = True

    def _init_db(self) -> None:
        with self._lock, contextlib.closing(sqlite3.connect(self.path, timeout=15.0)) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS citation_cache ("
                "cache_key TEXT PRIMARY KEY, "
                "payload TEXT NOT NULL, "
                "updated_at TEXT NOT NULL)"
            )
            conn.commit()

    def get(self, key: str) -> dict[str, Any] | None:
        if self._disabled:
            return None
        try:
            with self._lock, contextlib.closing(sqlite3.connect(self.path, timeout=15.0)) as conn:
                row = conn.execute(
                    "SELECT payload FROM citation_cache WHERE cache_key = ?", (key,)
                ).fetchone()
        except (sqlite3.Error, OSError):
            return None
        if not row:
            return None
        try:
            data = json.loads(row[0])
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None

    def set(self, key: str, payload: dict[str, Any]) -> None:
        if self._disabled:
            return
        now = datetime.datetime.now(datetime.UTC).isoformat()
        try:
            with self._lock, contextlib.closing(sqlite3.connect(self.path, timeout=15.0)) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO citation_cache (cache_key, payload, updated_at) VALUES (?, ?, ?)",
                    (key, json.dumps(payload, ensure_ascii=False), now),
                )
                conn.commit()
        except (sqlite3.Error, OSError):
            return


class CitationsEngine:
    name = "citations"

    def __init__(
        self,
        *,
        http_fetcher: HttpFetcher | None = None,
        cache_path: Path | None = None,
    ) -> None:
        self._http_fetcher = http_fetcher or _default_http_fetch
        self._cache_path = cache_path

    def run(self, ctx: AuditContext) -> list[Finding]:
        findings: list[Finding] = []
        findings.extend(self._check_float_cross_refs(ctx))
        findings.extend(self._check_bibliography_pairing(ctx))
        findings.extend(self._check_bibliography_hygiene(ctx))
        findings.extend(self._check_duplicate_references(ctx))
        if ctx.verify_citations and ctx.document.references:
            findings.extend(self._verify_references_online(ctx))
        return findings

    def _body_paragraphs(self, doc: DocumentIR) -> list[ParagraphIR]:
        """Return non-code paragraphs outside the References section."""
        body: list[ParagraphIR] = []
        in_refs = False
        for p in doc.paragraphs:
            if p.heading_level is not None and is_references_heading(p.text):
                in_refs = True
                continue
            if not in_refs and is_references_heading(p.text):
                in_refs = True
                continue
            if in_refs:
                if p.heading_level is not None and not is_references_heading(p.text):
                    in_refs = False
                else:
                    continue
            if not p.is_code_block and p.text.strip():
                body.append(p)
        return body

    def _check_float_cross_refs(self, ctx: AuditContext) -> list[Finding]:
        """CITE-001 (dangling table/figure refs) + CITE-002 (gaps, duplicates, orphan floats)."""
        doc = ctx.document
        src = doc.source_path
        findings: list[Finding] = []

        caption_texts: set[str] = set()
        declared_tables: list[tuple[str, int, str | None]] = []
        for t in doc.tables:
            if t.caption:
                caption_texts.add(t.caption.strip())
            if t.table_id:
                declared_tables.append((t.table_id.strip().upper(), t.index, t.caption))

        declared_figs: list[tuple[str, int, str]] = []
        for fig in doc.figures:
            caption_texts.add(fig.caption.strip())
            if fig.figure_id:
                declared_figs.append((fig.figure_id.strip().upper(), fig.paragraph_index, fig.caption))

        declared_table_set = {tid for tid, _, _ in declared_tables}
        declared_fig_set = {fid for fid, _, _ in declared_figs}

        referenced_tables: set[str] = set()
        referenced_figs: set[str] = set()
        reported_dangling: set[tuple[str, str]] = set()

        for p in self._body_paragraphs(doc):
            if p.text.strip() in caption_texts:
                continue
            clean = _mask_citation_noise(p.text)

            for m in TABLE_BODY_REF_RE.finditer(clean):
                raw_ids = m.group("en") or m.group("zh") or ""
                for tid in _expand_float_ids(raw_ids):
                    referenced_tables.add(tid)
                    if tid not in declared_table_set and ("table", tid) not in reported_dangling:
                        reported_dangling.add(("table", tid))
                        findings.append(
                            Finding(
                                rule_id="CITE-001",
                                engine="citations",
                                severity=Severity.CRITICAL,
                                title="Dangling Table cross-reference",
                                message=(
                                    f"Prose in P{p.index + 1} references Table {tid}, "
                                    f"but no caption matching Table {tid} exists in the document."
                                ),
                                location=Location(
                                    source_file=src,
                                    paragraph_index=p.index,
                                    section=" > ".join(p.section_path) if p.section_path else None,
                                ),
                                evidence={
                                    "referenced_id": f"Table {tid}",
                                    "declared_tables": sorted(declared_table_set),
                                    "quoted_text": _snippet_around(p.text, m.start(), m.end(), 160),
                                },
                                suggestion=f"Add Table {tid} caption or fix the cross-reference in P{p.index + 1}.",
                            )
                        )

            for m in FIG_BODY_REF_RE.finditer(clean):
                raw_ids = m.group("en") or m.group("zh") or ""
                for fid in _expand_float_ids(raw_ids):
                    referenced_figs.add(fid)
                    if fid not in declared_fig_set and ("figure", fid) not in reported_dangling:
                        reported_dangling.add(("figure", fid))
                        findings.append(
                            Finding(
                                rule_id="CITE-001",
                                engine="citations",
                                severity=Severity.CRITICAL,
                                title="Dangling Figure cross-reference",
                                message=(
                                    f"Prose in P{p.index + 1} references Figure {fid}, "
                                    f"but no caption matching Figure {fid} exists in the document."
                                ),
                                location=Location(
                                    source_file=src,
                                    paragraph_index=p.index,
                                    section=" > ".join(p.section_path) if p.section_path else None,
                                ),
                                evidence={
                                    "referenced_id": f"Figure {fid}",
                                    "declared_figures": sorted(declared_fig_set),
                                    "quoted_text": _snippet_around(p.text, m.start(), m.end(), 160),
                                },
                                suggestion=f"Add Figure {fid} caption or fix the cross-reference in P{p.index + 1}.",
                            )
                        )

        findings.extend(self._check_float_sequence("Table", declared_tables, referenced_tables, src))
        findings.extend(self._check_float_sequence("Figure", declared_figs, referenced_figs, src))
        for uref in doc.metadata.get("latex_unknown_refs", []):
            kind = str(uref.get("kind") or "Table")
            lbl = str(uref.get("label") or "")
            key = (kind.lower(), lbl.lower())
            if not lbl or key in reported_dangling:
                continue
            reported_dangling.add(key)
            p_idx = uref.get("paragraph_index")
            p_label = f"P{p_idx + 1}" if isinstance(p_idx, int) else "prose"
            findings.append(
                Finding(
                    rule_id="CITE-001",
                    engine="citations",
                    severity=Severity.CRITICAL,
                    title=f"Dangling {kind} cross-reference",
                    message=(
                        f"Prose in {p_label} references LaTeX label '{lbl}', "
                        f"but no matching \\label{{{lbl}}} exists in the document."
                    ),
                    location=Location(source_file=src, paragraph_index=p_idx if isinstance(p_idx, int) else None),
                    evidence={
                        "referenced_id": lbl,
                        "quoted_text": str(uref.get("quoted_text") or ""),
                    },
                    suggestion=f"Define \\label{{{lbl}}} on the corresponding {kind} or fix the \\ref command.",
                )
            )
        return findings

    def _check_float_sequence(
        self,
        kind: str,
        declared: list[tuple[str, int, str | None]],
        referenced: set[str],
        src: str,
    ) -> list[Finding]:
        if not declared:
            return []
        findings: list[Finding] = []
        counts = Counter(fid for fid, _, _ in declared)
        for fid, cnt in counts.items():
            if cnt > 1:
                findings.append(
                    Finding(
                        rule_id="CITE-002",
                        engine="citations",
                        severity=Severity.WARNING,
                        title=f"Duplicate {kind} caption number",
                        message=f"{kind} {fid} is declared {cnt} times in the document.",
                        location=Location(source_file=src),
                        evidence={"kind": kind, "id": fid, "count": cnt},
                        suggestion=f"Renumber duplicate {kind} {fid} captions.",
                    )
                )

        int_ids = sorted({int(fid) for fid, _, _ in declared if fid.isdigit()})
        if int_ids:
            expected_range = set(range(1, max(int_ids) + 1))
            missing = sorted(expected_range - set(int_ids))
            if missing:
                findings.append(
                    Finding(
                        rule_id="CITE-002",
                        engine="citations",
                        severity=Severity.WARNING,
                        title=f"{kind} numbering gap detected",
                        message=(
                            f"{kind} numbering skips {', '.join(map(str, missing))} "
                            f"(declared: {', '.join(map(str, int_ids))})."
                        ),
                        location=Location(source_file=src),
                        evidence={"kind": kind, "declared": int_ids, "missing": missing},
                        suggestion=f"Renumber {kind} captions sequentially without gaps.",
                    )
                )

        for fid, idx, cap in declared:
            if fid not in referenced:
                loc = Location(
                    source_file=src,
                    table_index=idx if kind == "Table" else None,
                    paragraph_index=idx if kind == "Figure" else None,
                )
                findings.append(
                    Finding(
                        rule_id="CITE-002",
                        engine="citations",
                        severity=Severity.WARNING,
                        title=f"Orphan {kind} never referenced in prose",
                        message=f"{kind} {fid} ({cap or 'untitled'}) is never cited in the main text.",
                        location=loc,
                        evidence={"kind": kind, "id": fid, "caption": cap},
                        suggestion=f"Reference {kind} {fid} in the text or move it to an appendix.",
                    )
                )
        return findings

    def _check_bibliography_pairing(self, ctx: AuditContext) -> list[Finding]:
        """CITE-003: Bidirectional pairing between in-text citations and References list."""
        doc = ctx.document
        src = doc.source_path
        refs = doc.references
        body_paras = self._body_paragraphs(doc)

        # Native LaTeX / BibTeX exact cite-key pairing when \cite{...} keys are present
        latex_cited: dict[str, int] = doc.metadata.get("latex_cited_keys") or {}
        if doc.doc_type == "latex" and latex_cited:
            if not refs:
                return [
                    Finding(
                        rule_id="CITE-003",
                        engine="citations",
                        severity=Severity.CRITICAL,
                        title="In-text BibTeX citations found but bibliography is missing",
                        message=(
                            f"Found {len(latex_cited)} LaTeX \\cite key(s), "
                            "but no .bib file or thebibliography environment was loaded."
                        ),
                        location=Location(source_file=src),
                        evidence={"cited_keys": sorted(latex_cited.keys())[:10]},
                        suggestion="Attach the companion .bib file or add a thebibliography block.",
                    )
                ]
            findings_bib: list[Finding] = []
            ref_by_bibkey = {r.cite_key.lower(): r for r in refs if r.cite_key}
            matched_bib_indices: set[int] = set()
            for key, p_idx in sorted(latex_cited.items()):
                ref_hit = ref_by_bibkey.get(key.lower())
                if ref_hit is not None:
                    matched_bib_indices.add(ref_hit.index)
                else:
                    findings_bib.append(
                        Finding(
                            rule_id="CITE-003",
                            engine="citations",
                            severity=Severity.CRITICAL,
                            title="In-text BibTeX citation missing from bibliography",
                            message=f"LaTeX citation \\cite{{{key}}} (P{p_idx + 1}) has no matching entry in the .bib / bibliography.",
                            location=Location(source_file=src, paragraph_index=p_idx),
                            evidence={"cite_key": key, "total_references": len(refs)},
                            suggestion=f"Add '@...{{{key}, ...}}' to your .bib file or fix the citation key.",
                        )
                    )
            for ref in refs:
                if ref.index not in matched_bib_indices:
                    findings_bib.append(
                        Finding(
                            rule_id="CITE-003",
                            engine="citations",
                            severity=Severity.WARNING,
                            title="Reference listed in bibliography is never cited in text",
                            message=f"Reference #{ref.index + 1} ('{ref.raw_text[:80]}...') is never cited in the body.",
                            location=Location(source_file=src, paragraph_index=ref.paragraph_index),
                            evidence={
                                "reference_index": ref.index + 1,
                                "cite_key": ref.cite_key,
                                "raw_text": ref.raw_text[:140],
                            },
                            suggestion="Cite this reference with \\cite{} or remove it from the .bib file.",
                        )
                    )
            return findings_bib

        cited_numeric: dict[str, int] = {}
        cited_author_year: dict[tuple[str, str | None, bool, int, str | None], tuple[int, str]] = {}

        def _record_ay(
            first_raw: str,
            second_raw: str | None,
            is_etal: bool,
            years_raw: str,
            p_idx: int,
            *,
            is_zh: bool = False,
        ) -> None:
            first_clean = self._clean_zh_narrative_author(first_raw) if is_zh else first_raw.strip()
            if is_zh:
                if len(first_clean) < 2:
                    return
                first_key = first_clean
                second_key = second_raw.strip() if second_raw else None
            else:
                first_key = _fold_ascii(first_clean)
                if first_key in STOP_AUTHOR_WORDS or len(first_key) < 2:
                    return
                second_key = _fold_ascii(second_raw) if second_raw else None
            for yr, sfx in _expand_year_specs(years_raw):
                disp_sfx = sfx or ""
                if is_etal:
                    disp = f"{first_clean} et al. ({yr}{disp_sfx})" if not is_zh else f"{first_clean}等 ({yr}{disp_sfx})"
                elif second_raw:
                    disp = f"{first_clean} & {second_raw} ({yr}{disp_sfx})"
                else:
                    disp = f"{first_clean} ({yr}{disp_sfx})"
                cited_author_year.setdefault((first_key, second_key, is_etal, yr, sfx), (p_idx, disp))

        for p in body_paras:
            clean = _mask_citation_noise(p.text)

            for m in NUMERIC_CITE_RE.finditer(clean):
                for key in _expand_numeric_list(m.group(1)):
                    cited_numeric.setdefault(key, p.index)

            for m in EN_PAREN_CITE_RE.finditer(clean):
                inner = m.group(1)
                for item in EN_AUTHOR_YEAR_ITEM_RE.finditer(inner):
                    _record_ay(
                        item.group("first"),
                        item.group("second"),
                        bool(item.group("etal")),
                        item.group("years"),
                        p.index,
                    )

            for m in EN_NARRATIVE_CITE_RE.finditer(clean):
                _record_ay(
                    m.group("first"),
                    m.group("second"),
                    bool(m.group("etal")),
                    m.group("years"),
                    p.index,
                )

            for m in ZH_PAREN_CITE_RE.finditer(clean):
                inner = m.group(1)
                for item in ZH_PAREN_ITEM_RE.finditer(inner):
                    _record_ay(
                        item.group("first"),
                        None,
                        bool(item.group("etal")),
                        item.group("years"),
                        p.index,
                        is_zh=True,
                    )

            for m in ZH_NARRATIVE_CITE_RE.finditer(clean):
                _record_ay(
                    m.group("first"),
                    None,
                    bool(m.group("etal")),
                    m.group("years"),
                    p.index,
                    is_zh=True,
                )

        if not refs:
            if ctx.profile == "academic" and (len(cited_numeric) + len(cited_author_year) >= 2):
                return [
                    Finding(
                        rule_id="CITE-003",
                        engine="citations",
                        severity=Severity.CRITICAL,
                        title="In-text citations found but References section is missing",
                        message=(
                            f"Found {len(cited_numeric) + len(cited_author_year)} in-text citation(s), "
                            "but no References / 参考文献 section was detected."
                        ),
                        location=Location(source_file=src),
                        evidence={
                            "numeric_citations": sorted(cited_numeric.keys())[:10],
                            "author_year_citations": [v[1] for v in list(cited_author_year.values())[:10]],
                        },
                        suggestion="Add a References / 参考文献 section containing all cited works.",
                    )
                ]
            return []

        findings: list[Finding] = []
        ref_by_num: dict[str, ReferenceIR] = {}
        for idx, ref in enumerate(refs, 1):
            key = ref.cite_key or str(idx)
            ref_by_num[key] = ref

        matched_ref_indices: set[int] = set()

        for num_key, p_idx in sorted(cited_numeric.items(), key=lambda x: int(x[0])):
            if num_key in ref_by_num:
                matched_ref_indices.add(ref_by_num[num_key].index)
            else:
                findings.append(
                    Finding(
                        rule_id="CITE-003",
                        engine="citations",
                        severity=Severity.CRITICAL,
                        title="In-text numeric citation missing from References",
                        message=f"Citation [{num_key}] (P{p_idx + 1}) does not exist in References ({len(refs)} entries).",
                        location=Location(source_file=src, paragraph_index=p_idx),
                        evidence={"cite_key": f"[{num_key}]", "total_references": len(refs)},
                        suggestion=f"Add entry [{num_key}] to References or correct the citation number.",
                    )
                )

        for (author_key, second_author, is_etal, year, year_suffix), (p_idx, display) in cited_author_year.items():
            matched_ref = self._match_author_year_ref(
                author_key, year, refs,
                second_author=second_author, is_etal=is_etal, year_suffix=year_suffix,
            )
            if matched_ref is not None:
                matched_ref_indices.add(matched_ref.index)
            else:
                findings.append(
                    Finding(
                        rule_id="CITE-003",
                        engine="citations",
                        severity=Severity.CRITICAL,
                        title="In-text author-year citation missing from References",
                        message=f"In-text citation '{display}' (P{p_idx + 1}) has no matching entry in References.",
                        location=Location(source_file=src, paragraph_index=p_idx),
                        evidence={"citation": display, "author": author_key, "year": year},
                        suggestion=f"Add '{display}' to the References section or check spelling/year.",
                    )
                )

        if cited_numeric or cited_author_year:
            for ref in refs:
                if ref.index not in matched_ref_indices:
                    findings.append(
                        Finding(
                            rule_id="CITE-003",
                            engine="citations",
                            severity=Severity.WARNING,
                            title="Reference listed in bibliography is never cited in text",
                            message=f"Reference #{ref.index + 1} ('{ref.raw_text[:80]}...') is never cited in the body.",
                            location=Location(source_file=src, paragraph_index=ref.paragraph_index),
                            evidence={"reference_index": ref.index + 1, "raw_text": ref.raw_text[:140]},
                            suggestion="Cite this reference in the main text or remove it from the bibliography.",
                        )
                    )
        return findings

    def _clean_zh_narrative_author(self, raw: str) -> str:
        cur = raw.strip()
        for _ in range(3):
            nxt = ZH_LEAD_PREFIX_RE.sub("", cur)
            if nxt != cur and len(nxt) >= 2:
                cur = nxt
            else:
                break
        if len(cur) >= 3:
            nxt = ZH_LEAD_SINGLE_CHAR_RE.sub("", cur)
            if len(nxt) >= 2:
                cur = nxt
        return cur

    def _match_author_year_ref(
        self,
        author_key: str,
        year: int,
        refs: list[ReferenceIR],
        *,
        second_author: str | None = None,
        is_etal: bool = False,
        year_suffix: str | None = None,
    ) -> ReferenceIR | None:
        is_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in author_key)
        same_year_refs = [ref for ref in refs if ref.year == year]
        if not same_year_refs:
            return None

        if year_suffix is not None:
            same_year_refs = [
                ref for ref in same_year_refs if ref.year_suffix is None or ref.year_suffix == year_suffix
            ]
            if not same_year_refs:
                return None

        best_ref: ReferenceIR | None = None
        best_score = -1

        fa_pat = None if is_cjk else re.compile(rf"^{re.escape(author_key)}(?:[^a-z]|$)")
        co_pat = None if is_cjk else re.compile(rf"(?<![a-z]){re.escape(author_key)}(?![a-z])")

        for ref in same_year_refs:
            score = 0
            if year_suffix is not None and ref.year_suffix == year_suffix:
                score += 10

            body_raw = re.sub(r"^\s*(?:\[\d+\]|\d+\.)\s*", "", ref.raw_text)
            lead_raw = body_raw[:140]
            lead_fold = lead_raw if is_cjk else _fold_ascii(lead_raw)

            matched_author = False
            if is_cjk:
                m_fa = ZH_FIRST_AUTHOR_RE.match(ref.raw_text)
                if m_fa and (m_fa.group(1) == author_key or author_key.endswith(m_fa.group(1))):
                    score += 6
                    matched_author = True
                elif author_key in lead_raw:
                    score += 2
                    matched_author = True
            else:
                if fa_pat and fa_pat.match(lead_fold):
                    score += 6
                    matched_author = True
                elif co_pat and co_pat.search(lead_fold):
                    score += 2
                    matched_author = True

            if not matched_author:
                continue

            if second_author is not None:
                if is_cjk:
                    score += 4 if second_author in lead_raw else -2
                else:
                    sec_pat = re.compile(rf"(?<![a-z]){re.escape(second_author)}(?![a-z])")
                    score += 4 if sec_pat.search(lead_fold) else -2

            # Cardinality hint on leading author/label block
            author_block = lead_raw.split(".")[0][:120]
            looks_etal = bool(re.search(r"\bet\s+al\b", lead_raw[:80], re.IGNORECASE))
            has_conj = bool(re.search(r"(?:\band\b|&)", author_block, re.IGNORECASE))
            looks_multi = looks_etal or (has_conj and author_block.count(",") >= 1)
            looks_single = (not looks_etal) and (not has_conj)

            if (is_etal and looks_multi) or (not is_etal and second_author is None and looks_single):
                score += 3

            if score > best_score:
                best_score = score
                best_ref = ref

        return best_ref

    def _check_bibliography_hygiene(self, ctx: AuditContext) -> list[Finding]:
        """CITE-005: Reference hygiene checks + EN/ZH & recent-5-year composition summary."""
        refs = ctx.document.references
        if not refs:
            return []

        src = ctx.document.source_path
        findings: list[Finding] = []
        en_cnt = 0
        zh_cnt = 0
        years: list[int] = []

        for ref in refs:
            if ref.lang == "zh":
                zh_cnt += 1
            else:
                en_cnt += 1

            if ref.year is not None:
                years.append(ref.year)
            else:
                findings.append(
                    Finding(
                        rule_id="CITE-005",
                        engine="citations",
                        severity=Severity.WARNING,
                        title="Reference entry missing publication year",
                        message=f"Reference #{ref.index + 1} has no recognizable 4-digit publication year.",
                        location=Location(source_file=src, paragraph_index=ref.paragraph_index),
                        evidence={"reference_index": ref.index + 1, "raw_text": ref.raw_text[:140]},
                        suggestion="Add the publication year to comply with APA / GB/T 7714 formatting.",
                    )
                )

            if len(ref.raw_text.strip()) < 22:
                findings.append(
                    Finding(
                        rule_id="CITE-005",
                        engine="citations",
                        severity=Severity.WARNING,
                        title="Malformed or truncated reference entry",
                        message=f"Reference #{ref.index + 1} ('{ref.raw_text}') looks incomplete.",
                        location=Location(source_file=src, paragraph_index=ref.paragraph_index),
                        evidence={"reference_index": ref.index + 1, "raw_text": ref.raw_text},
                        suggestion="Complete author, year, title, and publication venue for this reference.",
                    )
                )

        current_year = datetime.date.today().year
        recent_cutoff = current_year - 5
        recent_cnt = sum(1 for y in years if y >= recent_cutoff)
        total = len(refs)
        en_pct = round(en_cnt * 100.0 / total, 1)
        zh_pct = round(zh_cnt * 100.0 / total, 1)
        recent_pct = round(recent_cnt * 100.0 / total, 1)

        findings.append(
            Finding(
                rule_id="CITE-005",
                engine="citations",
                severity=Severity.INFO,
                title="Bibliography composition summary",
                message=(
                    f"{total} references: EN {en_cnt} ({en_pct}%), ZH {zh_cnt} ({zh_pct}%), "
                    f"recent 5 years (>={recent_cutoff}): {recent_cnt}/{total} ({recent_pct}%)."
                ),
                location=Location(source_file=src, paragraph_index=refs[0].paragraph_index),
                evidence={
                    "total": total,
                    "en_count": en_cnt,
                    "en_pct": en_pct,
                    "zh_count": zh_cnt,
                    "zh_pct": zh_pct,
                    "recent_5y_cutoff": recent_cutoff,
                    "recent_5y_count": recent_cnt,
                    "recent_5y_pct": recent_pct,
                },
                suggestion="Check target journal / course guidelines for English and recent-5-year citation ratios.",
            )
        )
        return findings

    def _check_duplicate_references(self, ctx: AuditContext) -> list[Finding]:
        """CITE-006: Duplicate DOI or normalized (title, year) bibliography entries."""
        refs = ctx.document.references
        if len(refs) < 2:
            return []

        src = ctx.document.source_path
        findings: list[Finding] = []
        seen_doi: dict[str, ReferenceIR] = {}
        seen_title_year: dict[tuple[str, int | None], ReferenceIR] = {}

        for ref in refs:
            if ref.doi:
                d_key = ref.doi.lower().strip()
                if d_key in seen_doi:
                    first = seen_doi[d_key]
                    findings.append(
                        Finding(
                            rule_id="CITE-006",
                            engine="citations",
                            severity=Severity.WARNING,
                            title="Duplicate bibliography entry (matching DOI)",
                            message=(
                                f"Reference #{ref.index + 1} duplicates Reference #{first.index + 1} "
                                f"with identical DOI '{ref.doi}'."
                            ),
                            location=Location(source_file=src, paragraph_index=ref.paragraph_index),
                            evidence={
                                "doi": ref.doi,
                                "first_index": first.index + 1,
                                "duplicate_index": ref.index + 1,
                            },
                            suggestion=f"Remove duplicate Reference #{ref.index + 1} and update in-text citations.",
                        )
                    )
                    continue
                seen_doi[d_key] = ref

            if ref.title_guess and len(_norm_title_key(ref.title_guess)) >= 10:
                ty_key = (_norm_title_key(ref.title_guess), ref.year)
                if ty_key in seen_title_year:
                    first = seen_title_year[ty_key]
                    findings.append(
                        Finding(
                            rule_id="CITE-006",
                            engine="citations",
                            severity=Severity.WARNING,
                            title="Duplicate bibliography entry (matching title & year)",
                            message=(
                                f"Reference #{ref.index + 1} duplicates Reference #{first.index + 1}: "
                                f"'{ref.title_guess}' ({ref.year})."
                            ),
                            location=Location(source_file=src, paragraph_index=ref.paragraph_index),
                            evidence={
                                "title": ref.title_guess,
                                "year": ref.year,
                                "first_index": first.index + 1,
                                "duplicate_index": ref.index + 1,
                            },
                            suggestion=f"Merge or remove duplicate Reference #{ref.index + 1}.",
                        )
                    )
                else:
                    seen_title_year[ty_key] = ref
        return findings

    def _verify_references_online(self, ctx: AuditContext) -> list[Finding]:
        """CITE-004: Opt-in zero-key online verification via CrossRef / arXiv / OpenAlex + SQLite cache."""
        refs = ctx.document.references
        src = ctx.document.source_path
        cache = _CitationCache(self._cache_path)

        findings: list[Finding] = []
        offline_failures = 0

        def verify_one(ref: ReferenceIR) -> tuple[ReferenceIR, dict[str, Any]]:
            if ref.doi:
                return (ref, self._lookup_crossref_doi(ref.doi, cache))
            if ref.arxiv_id:
                return (ref, self._lookup_arxiv(ref.arxiv_id, cache))
            if ref.title_guess and len(ref.title_guess.strip()) >= 12:
                return (ref, self._lookup_openalex_title(ref.title_guess, cache))
            return (ref, {"status": "skipped"})

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(verify_one, refs))

        for ref, res in results:
            status = res.get("status")
            loc = Location(source_file=src, paragraph_index=ref.paragraph_index)

            if status == "network_error":
                offline_failures += 1
                continue

            if status == "not_found":
                source_api = res.get("api", "public registry")
                sev = Severity.CRITICAL if ref.doi or ref.arxiv_id else Severity.WARNING
                findings.append(
                    Finding(
                        rule_id="CITE-004",
                        engine="citations",
                        severity=sev,
                        title="Unverified or possibly fabricated reference",
                        message=(
                            f"Reference #{ref.index + 1} could not be found in {source_api}: "
                            f"'{ref.doi or ref.arxiv_id or ref.title_guess}'."
                        ),
                        location=loc,
                        evidence={
                            "reference_index": ref.index + 1,
                            "api": source_api,
                            "doi": ref.doi,
                            "arxiv_id": ref.arxiv_id,
                            "title_guess": ref.title_guess,
                        },
                        suggestion="Verify this citation manually; the DOI/arXiv ID or title may be hallucinated or mistyped.",
                    )
                )
            elif status == "found":
                remote_title = str(res.get("title") or "")
                remote_year = res.get("year")
                if ref.doi and ref.title_guess and remote_title:
                    sim = _title_similarity(ref.title_guess, remote_title)
                    if sim < 0.35:
                        findings.append(
                            Finding(
                                rule_id="CITE-004",
                                engine="citations",
                                severity=Severity.CRITICAL,
                                title="DOI resolves to a different paper title",
                                message=(
                                    f"Reference #{ref.index + 1} DOI '{ref.doi}' resolves to "
                                    f"'{remote_title}', which does not match '{ref.title_guess}'."
                                ),
                                location=loc,
                                evidence={
                                    "reference_index": ref.index + 1,
                                    "doi": ref.doi,
                                    "draft_title": ref.title_guess,
                                    "resolved_title": remote_title,
                                    "similarity": round(sim, 3),
                                },
                                suggestion="Check whether the DOI was copy-pasted from a different paper.",
                            )
                        )
                        continue
                if ref.year and isinstance(remote_year, int) and abs(ref.year - remote_year) >= 2:
                    findings.append(
                        Finding(
                            rule_id="CITE-004",
                            engine="citations",
                            severity=Severity.WARNING,
                            title="Reference publication year contradicts registry metadata",
                            message=(
                                f"Reference #{ref.index + 1} lists year {ref.year}, "
                                f"but {res.get('api')} records publication year {remote_year} for '{remote_title}'."
                            ),
                            location=loc,
                            evidence={
                                "reference_index": ref.index + 1,
                                "draft_year": ref.year,
                                "resolved_year": remote_year,
                                "resolved_title": remote_title,
                            },
                            suggestion=f"Verify whether the publication year should be {remote_year}.",
                        )
                    )

        if offline_failures > 0:
            findings.append(
                Finding(
                    rule_id="CITE-004",
                    engine="citations",
                    severity=Severity.INFO,
                    title="Online citation verification partially offline",
                    message=(
                        f"{offline_failures}/{len(refs)} reference(s) could not be verified online "
                        "due to network unavailability or timeout (graceful offline fallback)."
                    ),
                    location=Location(source_file=src),
                    evidence={"offline_failures": offline_failures, "total_references": len(refs)},
                    suggestion="Re-run with --verify-citations when online to complete registry verification.",
                )
            )
        return findings

    def _lookup_crossref_doi(self, doi: str, cache: _CitationCache) -> dict[str, Any]:
        cache_key = f"crossref:{doi.lower()}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        url = f"https://api.crossref.org/works/{urllib.parse.quote(doi, safe='')}"
        try:
            status, body = self._http_fetcher(url, 5.0)
        except Exception:
            return {"status": "network_error", "api": "CrossRef"}

        if status == 404:
            res = {"status": "not_found", "api": "CrossRef"}
            cache.set(cache_key, res)
            return res
        if status != 200:
            return {"status": "network_error", "api": "CrossRef"}

        try:
            msg = json.loads(body).get("message", {})
            titles = msg.get("title") or []
            title = titles[0] if titles else ""
            year = None
            for date_key in ("issued", "published-print", "published-online", "created"):
                parts = msg.get(date_key, {}).get("date-parts", [])
                if parts and parts[0] and isinstance(parts[0][0], int):
                    year = parts[0][0]
                    break
            res = {"status": "found", "api": "CrossRef", "title": title, "year": year}
            cache.set(cache_key, res)
            return res
        except Exception:
            return {"status": "network_error", "api": "CrossRef"}

    def _lookup_arxiv(self, arxiv_id: str, cache: _CitationCache) -> dict[str, Any]:
        cache_key = f"arxiv:{arxiv_id.lower()}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        url = f"https://export.arxiv.org/api/query?id_list={urllib.parse.quote(arxiv_id)}"
        try:
            status, body = self._http_fetcher(url, 5.0)
        except Exception:
            return {"status": "network_error", "api": "arXiv"}

        if status != 200:
            return {"status": "network_error", "api": "arXiv"}
        try:
            root = ET.fromstring(body)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            entry = root.find("atom:entry", ns)
            if entry is None:
                res = {"status": "not_found", "api": "arXiv"}
            else:
                title_el = entry.find("atom:title", ns)
                pub_el = entry.find("atom:published", ns)
                title = " ".join((title_el.text or "").split()) if title_el is not None else ""
                if not title or title.lower() == "error":
                    res = {"status": "not_found", "api": "arXiv"}
                else:
                    year = int(pub_el.text[:4]) if (pub_el is not None and pub_el.text and pub_el.text[:4].isdigit()) else None
                    res = {"status": "found", "api": "arXiv", "title": title, "year": year}
            cache.set(cache_key, res)
            return res
        except Exception:
            return {"status": "network_error", "api": "arXiv"}

    def _lookup_openalex_title(self, title: str, cache: _CitationCache) -> dict[str, Any]:
        cache_key = f"openalex:{_norm_title_key(title)}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        url = f"https://api.openalex.org/works?search={urllib.parse.quote(title)}&per-page=3"
        try:
            status, body = self._http_fetcher(url, 5.0)
        except Exception:
            return {"status": "network_error", "api": "OpenAlex"}

        if status != 200:
            return {"status": "network_error", "api": "OpenAlex"}
        try:
            items = json.loads(body).get("results", [])
            best_title = ""
            best_year = None
            best_sim = 0.0
            for it in items:
                cand_title = str(it.get("title") or "")
                sim = _title_similarity(title, cand_title)
                if sim > best_sim:
                    best_sim = sim
                    best_title = cand_title
                    best_year = it.get("publication_year")
            if best_sim >= 0.60:
                res = {"status": "found", "api": "OpenAlex", "title": best_title, "year": best_year}
            else:
                res = {"status": "not_found", "api": "OpenAlex"}
            cache.set(cache_key, res)
            return res
        except Exception:
            return {"status": "network_error", "api": "OpenAlex"}
