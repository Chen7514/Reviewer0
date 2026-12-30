"""Clean bilingual (EN / ZH) terminal reporter for Reviewer0 CLI."""

from __future__ import annotations

from reviewer0.i18n import (
    PROFILE_ZH,
    SEVERITY_ZH,
    VERDICT_ZH,
    localize_finding,
    resolve_output_lang,
)
from reviewer0.models import AuditReport, Severity


def render_terminal(report: AuditReport, *, color: bool = False, lang: str | None = None) -> str:
    def paint(text: str, code: str) -> str:
        if not color:
            return text
        return f"\033[{code}m{text}\033[0m"

    ui_lang = resolve_output_lang(report.language_hint, lang)
    verdict_code = "31;1" if report.critical_count else ("33;1" if report.warning_count else "32;1")

    if ui_lang == "zh":
        verdict_txt = VERDICT_ZH.get(report.verdict, report.verdict)
        prof_res = PROFILE_ZH.get(report.profile_resolved, report.profile_resolved)
        prof_req = PROFILE_ZH.get(report.profile_requested, report.profile_requested)
        lines: list[str] = [
            "=" * 72,
            f"Reviewer0 审阅报告 | {paint(verdict_txt, verdict_code)} | 评分: {report.readiness_score}/100",
            "=" * 72,
            f"文档 : {report.source_path}",
            f"模式 : {prof_res}（请求：{prof_req}） | 语言: {report.language_hint}",
            f"汇总 : {report.summary.get('paragraphs', 0)} 段、"
            f"{report.summary.get('tables', 0)} 表、"
            f"{report.summary.get('figures', 0)} 图、"
            f"{report.summary.get('references', 0)} 篇文献",
            f"发现 : 共 {len(report.findings)} 处 "
            f"（{paint(str(report.critical_count) + ' 致命', '31;1')}、"
            f"{paint(str(report.warning_count) + ' 警告', '33;1')}、"
            f"{report.info_count} 提示）",
            "-" * 72,
        ]
        if not report.findings:
            lines.append("未发现确定性问题，可以提交给审稿人 2 号！")
            return "\n".join(lines)

        for idx, f in enumerate(report.findings, 1):
            sev_zh = SEVERITY_ZH.get(str(f.severity), str(f.severity))
            sev_tag = f"[{sev_zh}]"
            if f.severity == Severity.CRITICAL:
                sev_tag = paint(sev_tag, "31;1")
            elif f.severity == Severity.WARNING:
                sev_tag = paint(sev_tag, "33;1")
            else:
                sev_tag = paint(sev_tag, "36")
            t_zh, m_zh, s_zh = localize_finding(f, "zh")
            lines.append(f"{idx:>2}. {sev_tag} {f.rule_id} — {t_zh}")
            lines.append(f"    位置 : {f.location.format_short()}")
            lines.append(f"    详情 : {m_zh}")
            if s_zh:
                lines.append(f"    建议 : {s_zh}")
        return "\n".join(lines)

    lines = [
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

        t_en, m_en, s_en = localize_finding(f, "en")
        lines.append(f"{idx:>2}. {sev_tag} {f.rule_id} — {t_en}")
        lines.append(f"    Where : {f.location.format_short()}")
        lines.append(f"    Detail: {m_en}")
        if s_en:
            lines.append(f"    Fix   : {s_en}")

    return "\n".join(lines)
