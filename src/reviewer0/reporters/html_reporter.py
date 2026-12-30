"""Single-file self-contained interactive HTML audit report (zero external CDN)."""

from __future__ import annotations

import html
import json
from typing import Any

from reviewer0 import __version__
from reviewer0.i18n import localize_finding
from reviewer0.models import AuditReport, Finding
from reviewer0.reporters.markdown_reporter import render_markdown

ENGINE_LABELS: dict[str, str] = {
    "math": "Math & Stats",
    "reconcile": "3-Way Reconcile",
    "citations": "Citations & Refs",
    "hygiene": "Format & Hygiene",
}


def _display_path(raw_path: str) -> str:
    """Normalize relative Windows backslashes to forward slashes for clean cross-platform display."""
    if not raw_path:
        return raw_path
    is_abs_win = len(raw_path) >= 2 and raw_path[1] == ":"
    if not is_abs_win and not raw_path.startswith("/"):
        return raw_path.replace("\\", "/")
    return raw_path


def _esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def _safe_json_for_script(obj: Any) -> str:
    """Serialize JSON safely for embedding inside an HTML <script> block."""
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("<!--", "<\\!--")


def _verdict_class(report: AuditReport) -> str:
    if report.critical_count > 0:
        return "verdict-reject"
    if report.warning_count >= 3:
        return "verdict-major"
    if report.warning_count > 0:
        return "verdict-minor"
    return "verdict-ready"


def _render_evidence_block(finding: Finding) -> str:
    ev = finding.evidence or {}
    if not ev:
        return ""

    parts: list[str] = []

    quoted = ev.get("quoted_text")
    if quoted:
        parts.append(
            f'<div class="ev-quote"><span class="ev-label" data-i18n="context">Context</span>'
            f'<code>{_esc(quoted)}</code></div>'
        )

    # Side-by-side observed vs expected comparison when present
    obs = ev.get("observed") if "observed" in ev else ev.get("prose_value") or ev.get("observed_sum")
    exp = (
        ev.get("expected")
        if "expected" in ev
        else ev.get("expected_rounded")
        or ev.get("source_value")
        or ev.get("recomputed")
        or ev.get("table_cell")
        or ev.get("expected_sum")
    )
    if obs is not None and exp is not None:
        parts.append(
            '<div class="ev-diff">'
            '<div class="diff-box diff-obs">'
            '<span class="diff-tag" data-i18n="observed">Observed in Draft</span>'
            f'<span class="diff-val">{_esc(obs)}</span></div>'
            '<div class="diff-arrow" aria-hidden="true">&harr;</div>'
            '<div class="diff-box diff-exp">'
            '<span class="diff-tag" data-i18n="expected">Expected / Source</span>'
            f'<span class="diff-val">{_esc(exp)}</span></div>'
            "</div>"
        )

    # Remaining structured metadata pills
    skip_keys = {
        "quoted_text",
        "observed",
        "expected",
        "prose_value",
        "expected_rounded",
        "source_value",
        "recomputed",
        "table_cell",
        "observed_sum",
        "expected_sum",
    }
    pills: list[str] = []
    for k, v in ev.items():
        if k in skip_keys or v is None or v == "":
            continue
        v_str = json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (dict, list)) else str(v)
        if len(v_str) > 90:
            v_str = v_str[:87] + "..."
        pills.append(
            f'<span class="meta-pill"><b>{_esc(k)}</b>: {_esc(v_str)}</span>'
        )
    if pills:
        parts.append(f'<div class="ev-pills">{"".join(pills)}</div>')

    return f'<div class="ev-wrap">{"".join(parts)}</div>' if parts else ""


def _render_finding_card(idx: int, f: Finding) -> str:
    sev_low = str(f.severity).lower()
    engine_label = ENGINE_LABELS.get(f.engine, f.engine)
    en_title, en_msg, en_sug = f.i18n_en if f.i18n_en is not None else (f.title, f.message, f.suggestion)
    t_zh, m_zh, s_zh = localize_finding(f, "zh")
    search_blob = f"{f.rule_id} {f.engine} {f.severity} {en_title} {t_zh} {en_msg} {m_zh} {f.location.format_short()}".lower()
    ev_html = _render_evidence_block(f)
    fix_html = (
        '<div class="fix-box"><span class="fix-label" data-i18n="suggestedFix">Suggested Fix</span>'
        f'<span class="js-fix-text">{_esc(en_sug)}</span></div>'
        if en_sug or s_zh
        else ""
    )

    return (
        f'<article class="finding-card sev-{_esc(sev_low)}" data-idx="{idx - 1}" '
        f'data-engine="{_esc(f.engine)}" data-severity="{_esc(f.severity)}" '
        f'data-search="{_esc(search_blob)}">'
        '<div class="card-top">'
        '<div class="card-badges">'
        f'<span class="badge badge-{_esc(sev_low)} js-sev-badge" data-sev="{_esc(f.severity)}">{_esc(f.severity)}</span>'
        f'<span class="badge badge-rule">{_esc(f.rule_id)}</span>'
        f'<span class="badge badge-engine" data-engine-label="{_esc(f.engine)}">{_esc(engine_label)}</span>'
        "</div>"
        f'<span class="card-loc">{_esc(f.location.format_short())}</span>'
        "</div>"
        f'<h3 class="card-title"><span class="card-idx">#{idx}</span> <span class="js-title-text">{_esc(en_title)}</span></h3>'
        f'<p class="card-msg js-msg-text">{_esc(en_msg)}</p>'
        f"{ev_html}"
        f"{fix_html}"
        "</article>"
    )


def render_html(report: AuditReport) -> str:
    """Render a self-contained interactive HTML report with zero external assets."""
    score = report.readiness_score
    ring_color = "#10b981" if score >= 85 else ("#f59e0b" if score >= 60 else "#ef4444")
    circumference = 2 * 3.14159265 * 42
    dash_offset = circumference * (1.0 - score / 100.0)

    md_checklist_en = render_markdown(report, lang="en")
    md_checklist_zh = render_markdown(report, lang="zh")
    findings_i18n = []
    for f in report.findings:
        en_t, en_m, en_s = f.i18n_en if f.i18n_en is not None else (f.title, f.message, f.suggestion)
        t_zh, m_zh, s_zh = localize_finding(f, "zh")
        findings_i18n.append(
            {
                "en": {"title": en_t, "message": en_m, "suggestion": en_s},
                "zh": {"title": t_zh, "message": m_zh, "suggestion": s_zh},
            }
        )
    findings_by_engine = report.summary.get("findings_by_engine", {})
    cards_html = (
        "\n".join(_render_finding_card(i, f) for i, f in enumerate(report.findings, 1))
        if report.findings
        else (
            '<div class="empty-state">'
            '<div class="empty-icon">&#10003;</div>'
            '<h3 data-i18n="emptyTitle">Zero deterministic issues detected</h3>'
            '<p data-i18n="emptyDesc">All active arithmetic, reconciliation, citation, and hygiene checks passed. Ready for Reviewer 2!</p>'
            "</div>"
        )
    )

    engine_buttons = [
        '<button class="chip active" data-filter-engine="all">'
        '<span data-i18n="allEngines">All Engines</span> '
        f'<span class="chip-cnt">{len(report.findings)}</span></button>'
    ]
    for eng_key, eng_label in ENGINE_LABELS.items():
        cnt = int(findings_by_engine.get(eng_key, sum(1 for f in report.findings if f.engine == eng_key)))
        engine_buttons.append(
            f'<button class="chip" data-filter-engine="{_esc(eng_key)}">'
            f'<span data-engine-label="{_esc(eng_key)}">{_esc(eng_label)}</span> '
            f'<span class="chip-cnt">{cnt}</span></button>'
        )

    display_source = _display_path(report.source_path)
    data_sources_str = ", ".join(_display_path(p) for p in report.data_paths) if report.data_paths else "None attached"
    initial_lang = "zh" if report.language_hint == "zh" else "en"

    return f"""<!DOCTYPE html>
<html lang="{initial_lang}" data-theme="light" data-lang="{initial_lang}">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Reviewer0 Audit Report — {_esc(report.verdict)}</title>
<style>
:root {{
  --bg: #f6f7fb;
  --surface: #ffffff;
  --surface-alt: #f1f5f9;
  --text: #0f172a;
  --muted: #475569;
  --border: #e2e8f0;
  --crit: #dc2626;
  --crit-bg: #fef2f2;
  --warn: #d97706;
  --warn-bg: #fffbeb;
  --info: #0284c7;
  --info-bg: #f0f9ff;
  --ok: #059669;
  --ok-bg: #ecfdf5;
  --accent: #2563eb;
  --accent-btn: #2563eb;
  --shadow: 0 1px 3px rgba(15, 23, 42, 0.08), 0 4px 14px rgba(15, 23, 42, 0.04);
  --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
}}
[data-theme="dark"] {{
  --bg: #0b1120;
  --surface: #111827;
  --surface-alt: #1e293b;
  --text: #f1f5f9;
  --muted: #94a3b8;
  --border: #273549;
  --crit: #f87171;
  --crit-bg: rgba(239, 68, 68, 0.14);
  --warn: #fbbf24;
  --warn-bg: rgba(245, 158, 11, 0.14);
  --info: #38bdf8;
  --info-bg: rgba(14, 165, 233, 0.14);
  --ok: #34d399;
  --ok-bg: rgba(16, 185, 129, 0.14);
  --accent: #60a5fa;
  --accent-btn: #2563eb;
  --shadow: 0 2px 10px rgba(0, 0, 0, 0.35);
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: var(--sans);
  background: var(--bg);
  color: var(--text);
  line-height: 1.55;
}}
.container {{
  max-width: 1080px;
  margin: 0 auto;
  padding: 24px 20px 64px;
}}
.topbar {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 18px;
  flex-wrap: wrap;
}}
.brand {{
  display: flex;
  align-items: baseline;
  gap: 10px;
}}
.brand h1 {{
  margin: 0;
  font-size: 20px;
  font-weight: 800;
  letter-spacing: -0.02em;
}}
.brand-sub {{
  font-size: 13px;
  color: var(--muted);
}}
.top-actions {{
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}}
.btn {{
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  padding: 7px 13px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: transform 0.08s ease, border-color 0.15s ease;
}}
.btn:hover {{ border-color: var(--accent); }}
.btn:active {{ transform: scale(0.98); }}
.btn-primary {{
  background: var(--accent-btn);
  color: #fff;
  border-color: transparent;
}}
.hero {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 24px;
  box-shadow: var(--shadow);
  display: grid;
  grid-template-columns: 120px 1fr;
  gap: 24px;
  align-items: center;
  margin-bottom: 20px;
}}
@media (max-width: 680px) {{
  .hero {{ grid-template-columns: 1fr; text-align: center; justify-items: center; }}
}}
.score-ring {{
  position: relative;
  width: 112px;
  height: 112px;
}}
.score-ring svg {{
  transform: rotate(-90deg);
  width: 112px;
  height: 112px;
}}
.score-num {{
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}}
.score-num strong {{ font-size: 28px; line-height: 1; }}
.score-num span {{ font-size: 11px; color: var(--muted); text-transform: uppercase; margin-top: 3px; }}
.verdict-badge {{
  display: inline-block;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.06em;
  padding: 4px 10px;
  border-radius: 999px;
  margin-bottom: 8px;
}}
.verdict-reject {{ background: var(--crit-bg); color: var(--crit); border: 1px solid var(--crit); }}
.verdict-major {{ background: var(--warn-bg); color: var(--warn); border: 1px solid var(--warn); }}
.verdict-minor {{ background: var(--info-bg); color: var(--info); border: 1px solid var(--info); }}
.verdict-ready {{ background: var(--ok-bg); color: var(--ok); border: 1px solid var(--ok); }}
.doc-meta {{
  font-size: 13px;
  color: var(--muted);
  margin: 4px 0 14px;
  word-break: break-all;
}}
.stats-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 10px;
}}
.stat-card {{
  background: var(--surface-alt);
  border: 1px solid transparent;
  border-radius: 10px;
  padding: 10px 12px;
  cursor: pointer;
  transition: border-color 0.15s ease, transform 0.08s ease;
}}
.stat-card:hover {{ border-color: var(--accent); transform: translateY(-1px); }}
.stat-card .st-val {{ font-size: 20px; font-weight: 800; line-height: 1.1; }}
.stat-card .st-lbl {{ font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
.rule-zh-tag {{
  display: inline-block;
  margin-left: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
}}
@media print {{
  body {{ background: #fff !important; color: #000 !important; }}
  .top-actions, .controls {{ display: none !important; }}
  .hero, .finding-card {{ box-shadow: none !important; break-inside: avoid; page-break-inside: avoid; }}
}}
.st-crit .st-val {{ color: var(--crit); }}
.st-warn .st-val {{ color: var(--warn); }}
.st-info .st-val {{ color: var(--info); }}

.controls {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px 16px;
  margin-bottom: 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.controls-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
}}
.chip-group {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}}
.chip {{
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--text);
  border-radius: 999px;
  padding: 5px 11px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}}
.chip.active {{
  background: var(--accent-btn);
  color: #fff;
  border-color: var(--accent-btn);
}}
.chip-cnt {{
  opacity: 0.8;
  margin-left: 3px;
  font-weight: 700;
}}
.search-input {{
  min-width: 220px;
  flex: 1;
  max-width: 320px;
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg);
  color: var(--text);
  font-size: 13px;
}}
.visible-counter {{
  font-size: 12px;
  color: var(--muted);
}}

.finding-list {{
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.finding-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 4px solid var(--border);
  border-radius: 12px;
  padding: 16px 18px;
  box-shadow: var(--shadow);
}}
.finding-card.sev-critical {{ border-left-color: var(--crit); }}
.finding-card.sev-warning {{ border-left-color: var(--warn); }}
.finding-card.sev-info {{ border-left-color: var(--info); }}
.finding-card.hidden {{ display: none; }}
.card-top {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}}
.card-badges {{ display: flex; gap: 6px; flex-wrap: wrap; }}
.badge {{
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 6px;
  font-family: var(--mono);
}}
.badge-critical {{ background: var(--crit-bg); color: var(--crit); }}
.badge-warning {{ background: var(--warn-bg); color: var(--warn); }}
.badge-info {{ background: var(--info-bg); color: var(--info); }}
.badge-rule {{ background: var(--surface-alt); color: var(--text); }}
.badge-engine {{ background: var(--surface-alt); color: var(--muted); font-family: var(--sans); }}
.card-loc {{
  font-size: 12px;
  font-family: var(--mono);
  color: var(--muted);
}}
.card-title {{
  margin: 0 0 6px;
  font-size: 16px;
  font-weight: 700;
}}
.card-idx {{ color: var(--muted); font-weight: 600; margin-right: 4px; }}
.card-msg {{ margin: 0 0 10px; font-size: 14px; color: var(--text); }}

.ev-wrap {{
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 10px;
}}
.ev-quote {{
  background: var(--surface-alt);
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 12px;
}}
.ev-quote code {{
  font-family: var(--mono);
  white-space: pre-wrap;
  word-break: break-word;
}}
.ev-label, .fix-label {{
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--muted);
  margin-right: 8px;
}}
.ev-diff {{
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  gap: 10px;
  align-items: center;
}}
@media (max-width: 600px) {{
  .ev-diff {{ grid-template-columns: 1fr; }}
  .diff-arrow {{ display: none; }}
}}
.diff-box {{
  border-radius: 8px;
  padding: 8px 12px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}}
.diff-obs {{ background: var(--crit-bg); border: 1px solid rgba(220, 38, 38, 0.25); }}
.diff-exp {{ background: var(--ok-bg); border: 1px solid rgba(5, 150, 105, 0.25); }}
.diff-tag {{ font-size: 11px; font-weight: 700; color: var(--muted); text-transform: uppercase; }}
.diff-val {{ font-family: var(--mono); font-size: 15px; font-weight: 700; }}
.diff-obs .diff-val {{ color: var(--crit); }}
.diff-exp .diff-val {{ color: var(--ok); }}
.diff-arrow {{ font-size: 18px; color: var(--muted); font-weight: 700; }}
.ev-pills {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.meta-pill {{
  font-size: 11.5px;
  background: var(--surface-alt);
  color: var(--muted);
  padding: 2px 8px;
  border-radius: 6px;
  font-family: var(--mono);
}}
.fix-box {{
  background: var(--info-bg);
  border-radius: 8px;
  padding: 8px 12px;
  font-size: 13px;
}}
.empty-state {{
  background: var(--surface);
  border: 1px dashed var(--ok);
  border-radius: 14px;
  padding: 40px 20px;
  text-align: center;
}}
.empty-icon {{
  width: 48px;
  height: 48px;
  margin: 0 auto 12px;
  border-radius: 999px;
  background: var(--ok-bg);
  color: var(--ok);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 24px;
  font-weight: 800;
}}
footer {{
  margin-top: 32px;
  text-align: center;
  font-size: 12px;
  color: var(--muted);
}}
</style>
</head>
<body>
<div class="container">
  <header class="topbar">
    <div class="brand">
      <h1>Reviewer0</h1>
      <span class="brand-sub" data-i18n="tagline">Let Reviewer 0 roast your draft before Reviewer 2 does.</span>
    </div>
    <div class="top-actions">
      <button class="btn btn-primary" id="copyMdBtn" data-i18n="copyMd">Copy Markdown Checklist</button>
      <button class="btn" id="printBtn" data-i18n="printBtn">Print / PDF</button>
      <button class="btn" id="langBtn">中文</button>
      <button class="btn" id="themeBtn" data-i18n="themeBtn">Toggle Dark Mode</button>
    </div>
  </header>

  <section class="hero">
    <div class="score-ring" title="Submission Readiness Score">
      <svg viewBox="0 0 100 100">
        <circle cx="50" cy="50" r="42" fill="none" stroke="var(--border)" stroke-width="9"></circle>
        <circle cx="50" cy="50" r="42" fill="none" stroke="{ring_color}" stroke-width="9"
          stroke-linecap="round" stroke-dasharray="{circumference:.2f}" stroke-dashoffset="{dash_offset:.2f}"></circle>
      </svg>
      <div class="score-num">
        <strong>{score}</strong>
        <span>/ 100</span>
      </div>
    </div>
    <div>
      <span class="verdict-badge {_verdict_class(report)}" id="verdictBadge" data-verdict="{_esc(report.verdict)}">{_esc(report.verdict)}</span>
      <div class="doc-meta">
        <b data-i18n="metaDoc">Document:</b> {_esc(display_source)}<br />
        <b data-i18n="metaData">Data Sources:</b> <span{"" if report.data_paths else ' data-i18n="noneAttached"'}>{_esc(data_sources_str)}</span><br />
        <b data-i18n="metaProfile">Profile:</b> {_esc(report.profile_resolved)} (requested: {_esc(report.profile_requested)}) &middot;
        <b data-i18n="metaLang">Language:</b> {_esc(report.language_hint)} &middot;
        <b data-i18n="metaParsed">Parsed:</b> {report.summary.get('paragraphs', 0)} <span data-i18n="unitPara">paragraphs</span>,
        {report.summary.get('tables', 0)} <span data-i18n="unitTbl">tables</span>,
        {report.summary.get('figures', 0)} <span data-i18n="unitFig">figures</span>,
        {report.summary.get('references', 0)} <span data-i18n="unitRef">refs</span>
      </div>
      <div class="stats-grid">
        <div class="stat-card st-crit" data-stat-sev="CRITICAL" title="Filter Critical"><div class="st-val">{report.critical_count}</div><div class="st-lbl" data-i18n="sevCritical">Critical</div></div>
        <div class="stat-card st-warn" data-stat-sev="WARNING" title="Filter Warning"><div class="st-val">{report.warning_count}</div><div class="st-lbl" data-i18n="sevWarning">Warning</div></div>
        <div class="stat-card st-info" data-stat-sev="INFO" title="Filter Info"><div class="st-val">{report.info_count}</div><div class="st-lbl" data-i18n="sevInfo">Info</div></div>
        <div class="stat-card" data-stat-sev="ALL" title="Show All"><div class="st-val">{len(report.findings)}</div><div class="st-lbl" data-i18n="totalFindings">Total Findings</div></div>
      </div>
    </div>
  </section>

  <section class="controls">
    <div class="controls-row">
      <div class="chip-group" id="engineFilters">
        {"".join(engine_buttons)}
      </div>
      <input type="search" id="searchInput" class="search-input" placeholder="Search rule ID, table, keyword..." />
    </div>
    <div class="controls-row">
      <div class="chip-group" id="sevFilters">
        <button class="chip active" data-filter-sev="ALL" data-i18n="allSevs">All Severities</button>
        <button class="chip" data-filter-sev="CRITICAL"><span data-i18n="sevCritical">Critical</span> ({report.critical_count})</button>
        <button class="chip" data-filter-sev="WARNING"><span data-i18n="sevWarning">Warning</span> ({report.warning_count})</button>
        <button class="chip" data-filter-sev="INFO"><span data-i18n="sevInfo">Info</span> ({report.info_count})</button>
      </div>
      <span class="visible-counter" id="visibleCounter">Showing {len(report.findings)} of {len(report.findings)} findings</span>
    </div>
  </section>

  <main class="finding-list" id="findingList">
    {cards_html}
  </main>

  <footer>
    <span data-i18n="footerPrefix">Generated locally by Reviewer0</span> v{_esc(__version__)} &middot; <span data-i18n="footerSuffix">100% deterministic &middot; Zero API keys &middot; No document data uploaded.</span>
  </footer>
</div>

<script id="mdChecklistPayload" type="application/json">{_safe_json_for_script({"en": md_checklist_en, "zh": md_checklist_zh})}</script>
<script id="findingsI18nPayload" type="application/json">{_safe_json_for_script(findings_i18n)}</script>
<script>
(function() {{
  var activeEngine = 'all';
  var activeSev = 'ALL';
  var cards = Array.prototype.slice.call(document.querySelectorAll('.finding-card'));
  var searchEl = document.getElementById('searchInput');
  var counterEl = document.getElementById('visibleCounter');

  function applyFilters() {{
    var q = (searchEl.value || '').trim().toLowerCase();
    var shown = 0;
    cards.forEach(function(card) {{
      var engOk = activeEngine === 'all' || card.getAttribute('data-engine') === activeEngine;
      var sevOk = activeSev === 'ALL' || card.getAttribute('data-severity') === activeSev;
      var qOk = !q || (card.getAttribute('data-search') || '').indexOf(q) !== -1;
      if (engOk && sevOk && qOk) {{
        card.classList.remove('hidden');
        shown++;
      }} else {{
        card.classList.add('hidden');
      }}
    }});
    var isZh = document.documentElement.getAttribute('data-lang') === 'zh';
    counterEl.textContent = isZh
      ? '显示 ' + shown + ' / ' + cards.length + ' 条问题'
      : 'Showing ' + shown + ' of ' + cards.length + ' findings';
  }}

  document.querySelectorAll('#engineFilters .chip').forEach(function(btn) {{
    btn.addEventListener('click', function() {{
      document.querySelectorAll('#engineFilters .chip').forEach(function(b) {{ b.classList.remove('active'); }});
      btn.classList.add('active');
      activeEngine = btn.getAttribute('data-filter-engine');
      applyFilters();
    }});
  }});

  document.querySelectorAll('#sevFilters .chip').forEach(function(btn) {{
    btn.addEventListener('click', function() {{
      document.querySelectorAll('#sevFilters .chip').forEach(function(b) {{ b.classList.remove('active'); }});
      btn.classList.add('active');
      activeSev = btn.getAttribute('data-filter-sev');
      applyFilters();
    }});
  }});

  searchEl.addEventListener('input', applyFilters);

  document.getElementById('themeBtn').addEventListener('click', function() {{
    var root = document.documentElement;
    var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
  }});

  document.getElementById('printBtn').addEventListener('click', function() {{
    window.print();
  }});

  document.querySelectorAll('.stat-card[data-stat-sev]').forEach(function(card) {{
    card.addEventListener('click', function() {{
      var sev = card.getAttribute('data-stat-sev');
      activeSev = sev;
      document.querySelectorAll('#sevFilters .chip').forEach(function(b) {{
        b.classList.toggle('active', b.getAttribute('data-filter-sev') === sev);
      }});
      applyFilters();
      var listEl = document.getElementById('findingList');
      if (listEl && listEl.scrollIntoView) listEl.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
    }});
  }});

  var I18N = {{
    en: {{
      tagline: 'Let Reviewer 0 roast your draft before Reviewer 2 does.',
      copyMd: 'Copy Markdown Checklist',
      printBtn: 'Print / PDF',
      themeBtn: 'Toggle Dark Mode',
      langToggle: '中文',
      allEngines: 'All Engines',
      allSevs: 'All Severities',
      metaDoc: 'Document:',
      metaData: 'Data Sources:',
      metaProfile: 'Profile:',
      metaLang: 'Language:',
      metaParsed: 'Parsed:',
      noneAttached: 'None attached',
      unitPara: 'paragraphs',
      unitTbl: 'tables',
      unitFig: 'figures',
      unitRef: 'refs',
      emptyTitle: 'Zero deterministic issues detected',
      emptyDesc: 'All active arithmetic, reconciliation, citation, and hygiene checks passed. Ready for Reviewer 2!',
      footerPrefix: 'Generated locally by Reviewer0',
      footerSuffix: '100% deterministic · Zero API keys · No document data uploaded.',
      sevCritical: 'Critical',
      sevWarning: 'Warning',
      sevInfo: 'Info',
      totalFindings: 'Total Findings',
      context: 'Context',
      observed: 'Observed in Draft',
      expected: 'Expected / Source',
      suggestedFix: 'Suggested Fix',
      searchPlaceholder: 'Search rule ID, table, keyword...',
      engines: {{ math: 'Math & Stats', reconcile: '3-Way Reconcile', citations: 'Citations & Refs', hygiene: 'Format & Hygiene' }},
      sevs: {{ CRITICAL: 'CRITICAL', WARNING: 'WARNING', INFO: 'INFO' }},
      verdicts: {{
        'REJECTED BY REVIEWER 0': 'REJECTED BY REVIEWER 0',
        'MAJOR REVISION': 'MAJOR REVISION',
        'MINOR REVISION': 'MINOR REVISION',
        'READY FOR REVIEWER 2': 'READY FOR REVIEWER 2'
      }}
    }},
    zh: {{
      tagline: '在「审稿人 2 号」挑刺之前，让本地「审稿人 0 号」先把稿子拷打一遍。',
      copyMd: '复制 Markdown 清单',
      printBtn: '打印 / 导出 PDF',
      themeBtn: '切换深浅色',
      langToggle: 'EN',
      allEngines: '全部引擎',
      allSevs: '全部严重度',
      metaDoc: '文档：',
      metaData: '数据源：',
      metaProfile: '审阅模式：',
      metaLang: '语言：',
      metaParsed: '解析统计：',
      noneAttached: '未附加',
      unitPara: '段',
      unitTbl: '表',
      unitFig: '图',
      unitRef: '篇文献',
      emptyTitle: '未发现确定性问题',
      emptyDesc: '所有启用的算术、三方核对、引文与排版规范检查均已通过，可以提交给审稿人 2 号！',
      footerPrefix: '由 Reviewer0 本地生成',
      footerSuffix: '100% 确定性 · 零 API Key · 文稿数据不出本机。',
      sevCritical: '致命',
      sevWarning: '警告',
      sevInfo: '提示',
      totalFindings: '问题总数',
      context: '原文上下文',
      observed: '文稿当前值',
      expected: '期望值 / 源数据',
      suggestedFix: '修改建议',
      searchPlaceholder: '搜索规则编号、表格、关键词...',
      engines: {{ math: '表内算术', reconcile: '三方对账', citations: '图表与引文', hygiene: '排版与卫生' }},
      sevs: {{ CRITICAL: '致命', WARNING: '警告', INFO: '提示' }},
      verdicts: {{
        'REJECTED BY REVIEWER 0': '审稿人 0 号拒稿',
        'MAJOR REVISION': '建议大修',
        'MINOR REVISION': '建议小修',
        'READY FOR REVIEWER 2': '通过初审，可交审稿人 2 号'
      }}
    }}
  }};

  var findingsI18n = JSON.parse(document.getElementById('findingsI18nPayload').textContent);

  function applyLang(lang) {{
    var t = I18N[lang] || I18N.en;
    document.documentElement.setAttribute('data-lang', lang);
    document.getElementById('langBtn').textContent = t.langToggle;
    document.querySelectorAll('[data-i18n]').forEach(function(el) {{
      var k = el.getAttribute('data-i18n');
      if (t[k]) el.textContent = t[k];
    }});
    document.querySelectorAll('[data-engine-label]').forEach(function(el) {{
      var k = el.getAttribute('data-engine-label');
      if (t.engines[k]) el.textContent = t.engines[k];
    }});
    document.querySelectorAll('.js-sev-badge').forEach(function(el) {{
      var s = el.getAttribute('data-sev');
      if (t.sevs[s]) el.textContent = t.sevs[s];
    }});
    var vb = document.getElementById('verdictBadge');
    if (vb) {{
      var vKey = vb.getAttribute('data-verdict');
      if (t.verdicts[vKey]) vb.textContent = t.verdicts[vKey];
    }}
    searchEl.placeholder = t.searchPlaceholder;
    cards.forEach(function(card) {{
      var idx = parseInt(card.getAttribute('data-idx') || '-1', 10);
      var entry = findingsI18n[idx] && findingsI18n[idx][lang];
      if (!entry) return;
      var tEl = card.querySelector('.js-title-text');
      var mEl = card.querySelector('.js-msg-text');
      var fEl = card.querySelector('.js-fix-text');
      if (tEl) tEl.textContent = entry.title;
      if (mEl) mEl.textContent = entry.message;
      if (fEl) fEl.textContent = entry.suggestion;
    }});
    applyFilters();
  }}

  document.getElementById('langBtn').addEventListener('click', function() {{
    var cur = document.documentElement.getAttribute('data-lang') === 'zh' ? 'zh' : 'en';
    applyLang(cur === 'zh' ? 'en' : 'zh');
  }});

  window.addEventListener('message', function(ev) {{
    if (ev && ev.data && ev.data.type === 'r0-set-lang' && (ev.data.lang === 'en' || ev.data.lang === 'zh')) {{
      applyLang(ev.data.lang);
    }}
  }});

  if (document.documentElement.getAttribute('data-lang') === 'zh') {{
    applyLang('zh');
  }}

  function fallbackCopy(md) {{
    var ta = document.createElement('textarea');
    ta.value = md;
    document.body.appendChild(ta);
    ta.select();
    try {{
      document.execCommand('copy');
      copyBtn.textContent = 'Copied Checklist!';
      setTimeout(function() {{ copyBtn.textContent = 'Copy Markdown Checklist'; }}, 1800);
    }} finally {{
      document.body.removeChild(ta);
    }}
  }}

  var copyBtn = document.getElementById('copyMdBtn');
  copyBtn.addEventListener('click', function() {{
    var curLang = document.documentElement.getAttribute('data-lang') === 'zh' ? 'zh' : 'en';
    var mdMap = JSON.parse(document.getElementById('mdChecklistPayload').textContent);
    var md = mdMap[curLang] || mdMap.en;
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(md).then(function() {{
        copyBtn.textContent = 'Copied Checklist!';
        setTimeout(function() {{ copyBtn.textContent = 'Copy Markdown Checklist'; }}, 1800);
      }}).catch(function() {{
        fallbackCopy(md);
      }});
    }} else {{
      fallbackCopy(md);
    }}
  }});
}})();
</script>
</body>
</html>
"""
