"""Single-file self-contained interactive HTML audit report (zero external CDN)."""

from __future__ import annotations

import html
import json
from typing import Any

from reviewer0 import __version__
from reviewer0.models import AuditReport, Finding
from reviewer0.reporters.markdown_reporter import render_markdown

ENGINE_LABELS: dict[str, str] = {
    "math": "Math & Stats",
    "reconcile": "3-Way Reconcile",
    "citations": "Citations & Refs",
    "hygiene": "Format & Hygiene",
}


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
            f'<div class="ev-quote"><span class="ev-label">Context</span>'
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
            f'<div class="diff-box diff-obs"><span class="diff-tag">Observed in Draft</span>'
            f'<span class="diff-val">{_esc(obs)}</span></div>'
            '<div class="diff-arrow" aria-hidden="true">&harr;</div>'
            f'<div class="diff-box diff-exp"><span class="diff-tag">Expected / Source</span>'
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
    search_blob = f"{f.rule_id} {f.engine} {f.severity} {f.title} {f.message} {f.location.format_short()}".lower()
    ev_html = _render_evidence_block(f)
    fix_html = (
        f'<div class="fix-box"><span class="fix-label">Suggested Fix</span>'
        f'<span>{_esc(f.suggestion)}</span></div>'
        if f.suggestion
        else ""
    )

    return (
        f'<article class="finding-card sev-{_esc(sev_low)}" '
        f'data-engine="{_esc(f.engine)}" data-severity="{_esc(f.severity)}" '
        f'data-search="{_esc(search_blob)}">'
        '<div class="card-top">'
        '<div class="card-badges">'
        f'<span class="badge badge-{_esc(sev_low)}">{_esc(f.severity)}</span>'
        f'<span class="badge badge-rule">{_esc(f.rule_id)}</span>'
        f'<span class="badge badge-engine">{_esc(engine_label)}</span>'
        "</div>"
        f'<span class="card-loc">{_esc(f.location.format_short())}</span>'
        "</div>"
        f'<h3 class="card-title"><span class="card-idx">#{idx}</span> {_esc(f.title)}</h3>'
        f'<p class="card-msg">{_esc(f.message)}</p>'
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

    md_checklist = render_markdown(report)
    findings_by_engine = report.summary.get("findings_by_engine", {})
    cards_html = (
        "\n".join(_render_finding_card(i, f) for i, f in enumerate(report.findings, 1))
        if report.findings
        else (
            '<div class="empty-state">'
            '<div class="empty-icon">&#10003;</div>'
            "<h3>Zero deterministic issues detected</h3>"
            "<p>All active arithmetic, reconciliation, citation, and hygiene checks passed. Ready for Reviewer 2!</p>"
            "</div>"
        )
    )

    engine_buttons = ['<button class="chip active" data-filter-engine="all">All Engines '
                      f'<span class="chip-cnt">{len(report.findings)}</span></button>']
    for eng_key, eng_label in ENGINE_LABELS.items():
        cnt = int(findings_by_engine.get(eng_key, sum(1 for f in report.findings if f.engine == eng_key)))
        engine_buttons.append(
            f'<button class="chip" data-filter-engine="{_esc(eng_key)}">{_esc(eng_label)} '
            f'<span class="chip-cnt">{cnt}</span></button>'
        )

    data_sources_str = ", ".join(report.data_paths) if report.data_paths else "None attached"

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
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
  background: var(--accent);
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
  border-radius: 10px;
  padding: 10px 12px;
}}
.stat-card .st-val {{ font-size: 20px; font-weight: 800; line-height: 1.1; }}
.stat-card .st-lbl {{ font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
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
  background: var(--accent);
  color: #fff;
  border-color: var(--accent);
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
      <span class="brand-sub">Let Reviewer 0 roast your draft before Reviewer 2 does.</span>
    </div>
    <div class="top-actions">
      <button class="btn btn-primary" id="copyMdBtn">Copy Markdown Checklist</button>
      <button class="btn" id="themeBtn">Toggle Dark Mode</button>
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
      <span class="verdict-badge {_verdict_class(report)}">{_esc(report.verdict)}</span>
      <div class="doc-meta">
        <b>Document:</b> {_esc(report.source_path)}<br />
        <b>Data Sources:</b> {_esc(data_sources_str)}<br />
        <b>Profile:</b> {_esc(report.profile_resolved)} (requested: {_esc(report.profile_requested)}) &middot;
        <b>Language:</b> {_esc(report.language_hint)} &middot;
        <b>Parsed:</b> {report.summary.get('paragraphs', 0)} paragraphs,
        {report.summary.get('tables', 0)} tables,
        {report.summary.get('figures', 0)} figures,
        {report.summary.get('references', 0)} refs
      </div>
      <div class="stats-grid">
        <div class="stat-card st-crit"><div class="st-val">{report.critical_count}</div><div class="st-lbl">Critical</div></div>
        <div class="stat-card st-warn"><div class="st-val">{report.warning_count}</div><div class="st-lbl">Warning</div></div>
        <div class="stat-card st-info"><div class="st-val">{report.info_count}</div><div class="st-lbl">Info</div></div>
        <div class="stat-card"><div class="st-val">{len(report.findings)}</div><div class="st-lbl">Total Findings</div></div>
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
        <button class="chip active" data-filter-sev="ALL">All Severities</button>
        <button class="chip" data-filter-sev="CRITICAL">Critical ({report.critical_count})</button>
        <button class="chip" data-filter-sev="WARNING">Warning ({report.warning_count})</button>
        <button class="chip" data-filter-sev="INFO">Info ({report.info_count})</button>
      </div>
      <span class="visible-counter" id="visibleCounter">Showing {len(report.findings)} of {len(report.findings)} findings</span>
    </div>
  </section>

  <main class="finding-list" id="findingList">
    {cards_html}
  </main>

  <footer>
    Generated locally by Reviewer0 v{_esc(__version__)} &middot; 100% deterministic &middot; Zero API keys &middot; No document data uploaded.
  </footer>
</div>

<script id="mdChecklistPayload" type="application/json">{_safe_json_for_script(md_checklist)}</script>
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
    counterEl.textContent = 'Showing ' + shown + ' of ' + cards.length + ' findings';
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

  var copyBtn = document.getElementById('copyMdBtn');
  copyBtn.addEventListener('click', function() {{
    var md = JSON.parse(document.getElementById('mdChecklistPayload').textContent);
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(md).then(function() {{
        copyBtn.textContent = 'Copied Checklist!';
        setTimeout(function() {{ copyBtn.textContent = 'Copy Markdown Checklist'; }}, 1800);
      }});
    }} else {{
      var ta = document.createElement('textarea');
      ta.value = md;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
      copyBtn.textContent = 'Copied Checklist!';
      setTimeout(function() {{ copyBtn.textContent = 'Copy Markdown Checklist'; }}, 1800);
    }}
  }});
}})();
</script>
</body>
</html>
"""
