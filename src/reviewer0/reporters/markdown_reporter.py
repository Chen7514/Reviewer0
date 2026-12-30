"""Actionable bilingual (EN / ZH) Markdown fix checklist reporter."""

from __future__ import annotations

from reviewer0.i18n import PROFILE_ZH, VERDICT_ZH, localize_finding, resolve_output_lang
from reviewer0.models import AuditReport, Severity


def render_markdown(report: AuditReport, *, lang: str | None = None) -> str:
    ui_lang = resolve_output_lang(report.language_hint, lang)

    if ui_lang == "zh":
        verdict_txt = VERDICT_ZH.get(report.verdict, report.verdict)
        prof_res = PROFILE_ZH.get(report.profile_resolved, report.profile_resolved)
        prof_req = PROFILE_ZH.get(report.profile_requested, report.profile_requested)
        lines: list[str] = [
            f"# Reviewer0 审阅修复清单 — {verdict_txt}",
            "",
            f"- **文档**：`{report.source_path}`",
            f"- **就绪度评分**：**{report.readiness_score}/100**",
            f"- **审阅模式**：`{prof_res}`（请求：`{prof_req}`） | **语言**：`{report.language_hint}`",
            f"- **发现问题**：共 **{len(report.findings)}** 处 "
            f"（{report.critical_count} 致命、{report.warning_count} 警告、{report.info_count} 提示）",
            "",
        ]
        if not report.findings:
            lines.append("全部确定性检查均已通过，可以提交给审稿人 2 号！")
            return "\n".join(lines) + "\n"

        sec_labels = {
            Severity.CRITICAL: "致命问题 (CRITICAL)",
            Severity.WARNING: "警告问题 (WARNING)",
            Severity.INFO: "提示信息 (INFO)",
        }
        for severity in (Severity.CRITICAL, Severity.WARNING, Severity.INFO):
            group = [f for f in report.findings if f.severity == severity]
            if not group:
                continue
            lines.append(f"## {sec_labels[severity]} ({len(group)})")
            lines.append("")
            for f in group:
                t_zh, m_zh, s_zh = localize_finding(f, "zh")
                lines.append(f"- [ ] **`{f.rule_id}`** ({f.location.format_short()}) — **{t_zh}**")
                lines.append(f"  - {m_zh}")
                if s_zh:
                    lines.append(f"  - *修改建议*：{s_zh}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    lines = [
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
            t_en, m_en, s_en = localize_finding(f, "en")
            lines.append(f"- [ ] **`{f.rule_id}`** ({f.location.format_short()}) — **{t_en}**")
            lines.append(f"  - {m_en}")
            if s_en:
                lines.append(f"  - *Suggested fix*: {s_en}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
