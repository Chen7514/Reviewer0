"""Engine orchestration, profile auto-detection, and shared AuditContext."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, Protocol

from reviewer0.models import AuditReport, DataSourceIR, DocumentIR, Finding, ProfileName, Severity

ACADEMIC_SIGNAL_RE = re.compile(
    r"\b(?:abstract|references|bibliography|p-value|t-stat|std\.\s*err|regression|ols|panel\s+[ab])\b"
    r"|(?:摘要|参考文献|显著性|回归结果|标准误|实证分析|引言)",
    re.IGNORECASE,
)
BUSINESS_SIGNAL_RE = re.compile(
    r"\b(?:ebitda|revenue|guidance|quarter|q[1-4]\s*20\d{2}|kpi|okr|executive\s+summary|fy20\d{2})\b"
    r"|(?:营收|净利润|毛利率|同比|环比|业绩预告|投资建议|研报|季度报告)",
    re.IGNORECASE,
)


@dataclass(slots=True)
class AuditContext:
    document: DocumentIR
    data_sources: list[DataSourceIR] = field(default_factory=list)
    profile: Literal["academic", "business", "general"] = "general"
    verify_citations: bool = False
    lang: Literal["auto", "en", "zh"] = "auto"
    disabled_rules: set[str] = field(default_factory=set)


class RuleEngine(Protocol):
    name: str

    def run(self, ctx: AuditContext) -> list[Finding]: ...


def detect_profile(
    document: DocumentIR,
    requested: ProfileName = "auto",
) -> Literal["academic", "business", "general"]:
    if requested != "auto":
        return requested

    full_text = "\n".join(p.text for p in document.paragraphs if not p.is_code_block)[:15000]
    acad_hits = len(ACADEMIC_SIGNAL_RE.findall(full_text))
    if document.doc_type == "latex":
        acad_hits += 2
    if document.references:
        acad_hits += 3
    for tbl in document.tables:
        if tbl.note and re.search(r"\*\s*p\s*<|显著性|standard\s+error|标准误", tbl.note, re.IGNORECASE):
            acad_hits += 2

    biz_hits = len(BUSINESS_SIGNAL_RE.findall(full_text))

    if acad_hits >= 3 and acad_hits >= biz_hits:
        return "academic"
    if biz_hits >= 3 and biz_hits > acad_hits:
        return "business"
    return "general"


def get_default_engines() -> list[RuleEngine]:
    from reviewer0.engines.citations import CitationsEngine
    from reviewer0.engines.hygiene import HygieneEngine
    from reviewer0.engines.math_check import MathCheckEngine
    from reviewer0.engines.reconcile import ReconcileEngine

    return [
        MathCheckEngine(),
        ReconcileEngine(),
        CitationsEngine(),
        HygieneEngine(),
    ]


def run_audit(
    document: DocumentIR,
    data_sources: list[DataSourceIR] | None = None,
    *,
    profile: ProfileName = "auto",
    verify_citations: bool = False,
    lang: Literal["auto", "en", "zh"] = "auto",
    disabled_rules: set[str] | list[str] | None = None,
    engines: list[RuleEngine] | None = None,
) -> AuditReport:
    resolved_profile = detect_profile(document, requested=profile)
    effective_disabled: set[str] = {str(r).strip().upper() for r in (disabled_rules or []) if str(r).strip()}
    for r in document.metadata.get("suppressed_rules", []) or []:
        if str(r).strip():
            effective_disabled.add(str(r).strip().upper())

    ctx = AuditContext(
        document=document,
        data_sources=list(data_sources or []),
        profile=resolved_profile,
        verify_citations=verify_citations,
        lang=lang,
        disabled_rules=effective_disabled,
    )

    active_engines = engines if engines is not None else get_default_engines()
    findings: list[Finding] = []
    engine_counts: dict[str, int] = {}

    for eng in active_engines:
        eng_findings = eng.run(ctx)
        if "ALL" in effective_disabled:
            kept: list[Finding] = []
        elif effective_disabled:
            kept = [f for f in eng_findings if f.rule_id.upper() not in effective_disabled]
        else:
            kept = eng_findings
        findings.extend(kept)
        engine_counts[eng.name] = len(kept)

    severity_rank = {Severity.CRITICAL: 0, Severity.WARNING: 1, Severity.INFO: 2}
    findings.sort(
        key=lambda f: (
            severity_rank[f.severity],
            f.rule_id,
            f.location.table_index if f.location.table_index is not None else 999999,
            f.location.paragraph_index if f.location.paragraph_index is not None else 999999,
        )
    )

    summary = {
        "paragraphs": len(document.paragraphs),
        "tables": len(document.tables),
        "figures": len(document.figures),
        "references": len(document.references),
        "data_sources": len(ctx.data_sources),
        "findings_by_engine": engine_counts,
    }

    resolved_lang = document.language_hint if lang == "auto" else lang

    report = AuditReport(
        schema_version="1.0",
        source_path=document.source_path,
        data_paths=[ds.source_path for ds in ctx.data_sources],
        profile_requested=profile,
        profile_resolved=resolved_profile,
        language_hint=resolved_lang,
        findings=findings,
        summary=summary,
    )
    if lang == "zh":
        from reviewer0.i18n import localize_report_findings

        localize_report_findings(report, "zh")
    return report
