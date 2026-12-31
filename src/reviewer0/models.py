"""Unified Intermediate Representation (DocumentIR) and audit report data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal


class Severity(StrEnum):
    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    INFO = "INFO"


EngineName = Literal["math", "reconcile", "citations", "hygiene"]
DocType = Literal["docx", "markdown", "latex", "pdf"]
LangHint = Literal["zh", "en", "mixed"]
ProfileName = Literal["auto", "academic", "business", "general"]


@dataclass(slots=True)
class Location:
    source_file: str = ""
    paragraph_index: int | None = None
    table_index: int | None = None
    row: int | None = None
    col: int | None = None
    section: str | None = None

    def format_short(self) -> str:
        parts: list[str] = []
        if self.section:
            parts.append(self.section)
        if self.table_index is not None:
            t = f"Table #{self.table_index + 1}"
            if self.row is not None and self.col is not None:
                t += f" (R{self.row + 1}, C{self.col + 1})"
            elif self.row is not None:
                t += f" (R{self.row + 1})"
            elif self.col is not None:
                t += f" (C{self.col + 1})"
            parts.append(t)
        elif self.paragraph_index is not None:
            parts.append(f"P{self.paragraph_index + 1}")
        return " | ".join(parts) if parts else (self.source_file or "Document")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_file": self.source_file,
            "paragraph_index": self.paragraph_index,
            "table_index": self.table_index,
            "row": self.row,
            "col": self.col,
            "section": self.section,
        }


@dataclass(slots=True)
class Finding:
    rule_id: str
    engine: EngineName
    severity: Severity
    title: str
    message: str
    location: Location
    evidence: dict[str, Any] = field(default_factory=dict)
    suggestion: str = ""
    confidence: float = 1.0
    i18n_en: tuple[str, str, str] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "engine": self.engine,
            "severity": str(self.severity),
            "title": self.title,
            "message": self.message,
            "location": self.location.to_dict(),
            "evidence": _serialize_value(self.evidence),
            "suggestion": self.suggestion,
            "confidence": round(self.confidence, 3),
        }


@dataclass(slots=True)
class RunStyleMeta:
    text: str
    font_color: str | None = None
    highlight_color: str | None = None
    shading_fill: str | None = None
    is_hyperlink: bool = False
    is_tracked_insert: bool = False
    is_tracked_delete: bool = False
    has_comment_ref: bool = False
    style_name: str | None = None


@dataclass(slots=True)
class ParagraphIR:
    index: int
    text: str
    heading_level: int | None = None
    section_path: list[str] = field(default_factory=list)
    style_name: str | None = None
    is_code_block: bool = False
    runs_meta: list[RunStyleMeta] = field(default_factory=list)


@dataclass(slots=True)
class CellIR:
    text: str
    row_index: int
    col_index: int
    col_span: int = 1
    row_span: int = 1
    is_merged_continuation: bool = False
    shading_fill: str | None = None
    has_left_border: bool = False
    has_right_border: bool = False
    has_top_border: bool = False
    has_bottom_border: bool = False


@dataclass(slots=True)
class TableStyleMeta:
    has_vertical_borders: bool = False
    vertical_border_cells: int = 0
    shaded_cells: int = 0
    shading_colors: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TableIR:
    index: int
    table_id: str | None = None
    caption: str | None = None
    note: str | None = None
    headers: list[list[str]] = field(default_factory=list)
    rows: list[list[CellIR]] = field(default_factory=list)
    style_meta: TableStyleMeta = field(default_factory=TableStyleMeta)
    paragraph_index: int | None = None
    section_path: list[str] = field(default_factory=list)

    @property
    def flat_headers(self) -> list[str]:
        if not self.headers:
            return []
        max_cols = max(len(h) for h in self.headers)
        result: list[str] = []
        for c in range(max_cols):
            parts: list[str] = []
            for h_row in self.headers:
                if c < len(h_row):
                    val = h_row[c].strip()
                    if val and (not parts or parts[-1] != val):
                        parts.append(val)
            result.append(" / ".join(parts))
        return result


@dataclass(slots=True)
class FigureIR:
    index: int
    figure_id: str | None
    caption: str
    paragraph_index: int
    section_path: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ReferenceIR:
    index: int
    raw_text: str
    cite_key: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    year: int | None = None
    year_suffix: str | None = None
    authors: list[str] = field(default_factory=list)
    title_guess: str | None = None
    lang: Literal["zh", "en", "other"] = "en"
    paragraph_index: int | None = None


@dataclass(slots=True)
class DocumentIR:
    source_path: str
    doc_type: DocType
    language_hint: LangHint = "en"
    paragraphs: list[ParagraphIR] = field(default_factory=list)
    tables: list[TableIR] = field(default_factory=list)
    figures: list[FigureIR] = field(default_factory=list)
    references: list[ReferenceIR] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ColumnStats:
    name: str
    count: int
    non_null_count: int
    numeric_count: int
    total: Decimal | None = None
    mean: Decimal | None = None
    median: Decimal | None = None
    std: Decimal | None = None
    min_val: Decimal | None = None
    max_val: Decimal | None = None


@dataclass(slots=True)
class DataSourceIR:
    source_path: str
    sheet_name: str | None = None
    headers: list[str] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)
    numeric_columns: dict[str, ColumnStats] = field(default_factory=dict)


@dataclass(slots=True)
class AuditReport:
    schema_version: str
    source_path: str
    data_paths: list[str]
    profile_requested: ProfileName
    profile_resolved: Literal["academic", "business", "general"]
    language_hint: LangHint
    findings: list[Finding]
    summary: dict[str, Any] = field(default_factory=dict)

    @property
    def critical_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.CRITICAL)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.WARNING)

    @property
    def info_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.INFO)

    @property
    def readiness_score(self) -> int:
        from collections import Counter

        crit_penalty = self.critical_count * 18
        warn_by_rule = Counter(f.rule_id for f in self.findings if f.severity == Severity.WARNING)
        info_by_rule = Counter(f.rule_id for f in self.findings if f.severity == Severity.INFO)
        warn_penalty = sum(min(cnt, 3) * 6 for cnt in warn_by_rule.values())
        info_penalty = sum(min(cnt, 3) * 1 for cnt in info_by_rule.values())
        return max(0, min(100, 100 - (crit_penalty + warn_penalty + info_penalty)))

    @property
    def verdict(self) -> str:
        if self.critical_count > 0:
            return "REJECTED BY REVIEWER 0"
        if self.warning_count >= 3:
            return "MAJOR REVISION"
        if self.warning_count > 0:
            return "MINOR REVISION"
        return "READY FOR REVIEWER 2"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_path": self.source_path,
            "data_paths": self.data_paths,
            "profile_requested": self.profile_requested,
            "profile_resolved": self.profile_resolved,
            "language_hint": self.language_hint,
            "readiness_score": self.readiness_score,
            "verdict": self.verdict,
            "counts": {
                "total": len(self.findings),
                "critical": self.critical_count,
                "warning": self.warning_count,
                "info": self.info_count,
            },
            "summary": _serialize_value(self.summary),
            "findings": [f.to_dict() for f in self.findings],
        }


def _serialize_value(val: Any) -> Any:
    if isinstance(val, Decimal):
        return str(val)
    if isinstance(val, dict):
        return {str(k): _serialize_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_serialize_value(v) for v in val]
    return val
