"""Clean terminal reporter for Reviewer0 CLI."""

from __future__ import annotations

from reviewer0.models import AuditReport, Severity


def render_terminal(report: AuditReport, *, color: bool = False) -> str:
    def paint(text: str, code: str) -> str:
        if not color:
            return text
        return f"\033[{code}m{text}\033[0m"

    verdict_code = "31;1" if report.critical_count else ("33;1" if report.warning_count else "32;1")
    lines: list[str] = [
        "=" * 72,
        f"Reviewer0 Audit | {paint(report.verdict, verdict_code)} | Score: {report.readiness_score}/100",
        "=" * 72,
        f"Document : {report.source_path}",
        f"Profile  : {report.profile_resolved} (requested: {report.profile_requested}) | Lang: {report.language_hint}",
        f"Summary  : {report.summary.get('paragraphs', 0)} paragraphs, "
        f"{report.summary.get('tables', 0)} tables, "
        f"{report.summary.get('figures', 0)} figures, "
        f"{report.summary.get('references', 0)} refs",
        f"Findings : {len(report.findings)} total "
        f"({paint(str(report.critical_count) + ' CRITICAL', '31;1')}, "
        f"{paint(str(report.warning_count) + ' WARNING', '33;1')}, "
        f"{report.info_count} INFO)",
        "-" * 72,
    ]

    if not report.findings:
        lines.append("No deterministic issues found. Ready for Reviewer 2!")
        return "\n".join(lines)

    for idx, f in enumerate(report.findings, 1):
        sev_tag = f"[{f.severity}]"
        if f.severity == Severity.CRITICAL:
            sev_tag = paint(sev_tag, "31;1")
        elif f.severity == Severity.WARNING:
            sev_tag = paint(sev_tag, "33;1")
        else:
            sev_tag = paint(sev_tag, "36")

        lines.append(f"{idx:>2}. {sev_tag} {f.rule_id} — {f.title}")
        lines.append(f"    Where : {f.location.format_short()}")
        lines.append(f"    Detail: {f.message}")
        if f.suggestion:
            lines.append(f"    Fix   : {f.suggestion}")

    return "\n".join(lines)
