"""Actionable Markdown fix checklist reporter."""

from __future__ import annotations

from reviewer0.models import AuditReport, Severity


def render_markdown(report: AuditReport) -> str:
    lines: list[str] = [
        f"# Reviewer0 Audit Checklist — {report.verdict}",
        "",
        f"- **Document**: `{report.source_path}`",
        f"- **Readiness Score**: **{report.readiness_score}/100**",
        f"- **Profile**: `{report.profile_resolved}` (requested: `{report.profile_requested}`) | **Language**: `{report.language_hint}`",
        f"- **Findings**: **{len(report.findings)}** total "
        f"({report.critical_count} Critical, {report.warning_count} Warning, {report.info_count} Info)",
        "",
    ]

    if not report.findings:
        lines.append("All active deterministic checks passed. Ready for Reviewer 2!")
        return "\n".join(lines)

    for severity in (Severity.CRITICAL, Severity.WARNING, Severity.INFO):
        group = [f for f in report.findings if f.severity == severity]
        if not group:
            continue
        lines.append(f"## {severity} ({len(group)})")
        lines.append("")
        for f in group:
            lines.append(f"- [ ] **`{f.rule_id}`** ({f.location.format_short()}) — **{f.title}**")
            lines.append(f"  - {f.message}")
            if f.suggestion:
                lines.append(f"  - *Suggested fix*: {f.suggestion}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
