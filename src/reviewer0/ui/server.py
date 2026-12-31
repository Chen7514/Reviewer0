"""Localhost-only drag-and-drop Web UI powered strictly by Python stdlib http.server."""

from __future__ import annotations

import base64
import binascii
import json
import re
import tempfile
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from reviewer0 import __version__
from reviewer0.config import load_global_lang, save_global_lang
from reviewer0.engines.base import run_audit
from reviewer0.parsers import parse_document
from reviewer0.parsers.data_loader import load_data_sources
from reviewer0.reporters.html_reporter import render_html
from reviewer0.reporters.markdown_reporter import render_markdown

LOCAL_HOST = "127.0.0.1"
MAX_PAYLOAD_BYTES = 25 * 1024 * 1024  # 25 MB safety limit
ALLOWED_DOC_EXTS = {".docx", ".md", ".markdown", ".txt", ".tex", ".latex", ".pdf"}
ALLOWED_DATA_EXTS = {".csv", ".tsv", ".xlsx", ".xlsm", ".json", ".bib"}
VALID_PROFILES = {"auto", "academic", "business", "general"}


def _safe_filename(name: str, fallback: str) -> str:
    base = Path(name).name.strip()
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", base)
    return clean if clean else fallback


def _build_index_html() -> str:
    initial_cfg_lang = load_global_lang()
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Reviewer0 Local Workbench</title>
<style>
:root {{
  --bg: #f6f7fb;
  --surface: #ffffff;
  --surface-alt: #f1f5f9;
  --text: #0f172a;
  --muted: #475569;
  --border: #cbd5e1;
  --accent: #2563eb;
  --accent-bg: #eff6ff;
  --crit: #dc2626;
  --ok: #059669;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
  --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: var(--sans);
  background: var(--bg);
  color: var(--text);
}}
.wrap {{
  max-width: 1120px;
  margin: 0 auto;
  padding: 28px 20px 64px;
}}
header {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 22px;
}}
.logo {{
  display: flex;
  align-items: baseline;
  gap: 10px;
}}
.logo h1 {{ margin: 0; font-size: 24px; font-weight: 800; letter-spacing: -0.02em; }}
.logo span {{ color: var(--muted); font-size: 13px; }}
.pill-local {{
  font-size: 12px;
  font-weight: 700;
  color: var(--ok);
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  padding: 4px 10px;
  border-radius: 999px;
}}
.panel {{
  background: var(--surface);
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  padding: 22px;
  box-shadow: 0 2px 12px rgba(15, 23, 42, 0.05);
  margin-bottom: 20px;
}}
.drop-grid {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-bottom: 18px;
}}
@media (max-width: 720px) {{
  .drop-grid {{ grid-template-columns: 1fr; }}
}}
.dropzone {{
  border: 2px dashed var(--border);
  border-radius: 14px;
  padding: 24px 18px;
  text-align: center;
  background: var(--surface-alt);
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}}
.dropzone.dragover {{
  border-color: var(--accent);
  background: var(--accent-bg);
}}
.dropzone h3 {{ margin: 0 0 6px; font-size: 15px; }}
.dropzone p {{ margin: 0; font-size: 12.5px; color: var(--muted); }}
.file-tags {{
  margin-top: 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  justify-content: center;
}}
.file-tag {{
  background: var(--surface);
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 3px 9px;
  font-size: 12px;
  font-family: var(--mono);
  display: inline-flex;
  align-items: center;
  gap: 6px;
}}
.file-tag button {{
  border: none;
  background: none;
  color: var(--muted);
  cursor: pointer;
  font-weight: 700;
  padding: 0 2px;
}}
.opts-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
  justify-content: space-between;
}}
.opts-left {{
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: center;
  font-size: 13.5px;
}}
select {{
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--surface);
  font-size: 13.5px;
}}
label.check {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}}
.btn-row {{ display: flex; gap: 10px; flex-wrap: wrap; }}
.btn {{
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  padding: 9px 18px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
}}
.btn-primary {{
  background: var(--accent);
  color: #fff;
  border-color: transparent;
}}
.btn:disabled {{ opacity: 0.55; cursor: not-allowed; }}
.status-msg {{
  margin-top: 12px;
  font-size: 13px;
  min-height: 20px;
}}
.status-err {{ color: var(--crit); font-weight: 600; }}
.status-ok {{ color: var(--ok); font-weight: 600; }}
.report-wrap {{
  display: none;
  background: var(--surface);
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  overflow: hidden;
  box-shadow: 0 2px 12px rgba(15, 23, 42, 0.06);
}}
.report-bar {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  background: var(--surface-alt);
  border-bottom: 1px solid #e2e8f0;
  gap: 10px;
  flex-wrap: wrap;
}}
iframe#reportFrame {{
  width: 100%;
  min-height: 780px;
  border: none;
  display: block;
}}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="logo">
      <h1>Reviewer0</h1>
      <span id="uiTagline">v{__version__} &middot; Let Reviewer 0 roast your draft before Reviewer 2 does.</span>
    </div>
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
      <button class="btn" id="uiLangBtn" style="padding:5px 12px;font-size:12px;">中文</button>
      <span class="pill-local" id="uiLocalPill">Localhost-Only &middot; Zero API Key</span>
    </div>
  </header>

  <section class="panel">
    <div class="drop-grid">
      <div class="dropzone" id="docDrop">
        <h3>1. Drop Manuscript / Report</h3>
        <p>Supports <code>.docx</code>, <code>.md</code>, <code>.txt</code>, <code>.tex</code>, <code>.pdf</code> (click or drag here)</p>
        <input type="file" id="docInput" accept=".docx,.md,.markdown,.txt,.tex,.latex,.pdf" hidden />
        <div class="file-tags" id="docTags"></div>
      </div>
      <div class="dropzone" id="dataDrop">
        <h3>2. Drop Source Data / .bib (Optional)</h3>
        <p>Supports <code>.csv</code>, <code>.tsv</code>, <code>.xlsx</code>, <code>.json</code>, <code>.bib</code> (multiple allowed)</p>
        <input type="file" id="dataInput" accept=".csv,.tsv,.xlsx,.xlsm,.json,.bib" multiple hidden />
        <div class="file-tags" id="dataTags"></div>
      </div>
    </div>

    <div class="opts-row">
      <div class="opts-left">
        <label><span id="uiProfileLbl">Profile:</span>
          <select id="profileSelect">
            <option value="auto" selected>Auto-detect</option>
            <option value="academic">Academic Paper</option>
            <option value="business">Business / Financial Report</option>
            <option value="general">General Document</option>
          </select>
        </label>
        <label class="check">
          <input type="checkbox" id="verifyCiteChk" />
          <span id="uiVerifyLbl">Verify DOIs / titles online (CrossRef / OpenAlex / arXiv, free &amp; zero-key)</span>
        </label>
      </div>
      <div class="btn-row">
        <button class="btn" id="demoBtn">Try Built-in Demo</button>
        <button class="btn" id="clearBtn">Clear</button>
        <button class="btn btn-primary" id="runBtn" disabled>Run Reviewer0 Audit</button>
      </div>
    </div>
    <div class="status-msg" id="statusMsg"></div>
  </section>

  <section class="report-wrap" id="reportWrap">
    <div class="report-bar">
      <strong id="reportSummary">Audit Report</strong>
      <div class="btn-row">
        <button class="btn" id="downloadHtmlBtn">Download HTML Report</button>
        <button class="btn" id="downloadMdBtn">Download Markdown Checklist</button>
      </div>
    </div>
    <iframe id="reportFrame" title="Reviewer0 Audit Report"></iframe>
  </section>
</div>

<script>
(function() {{
  var docFile = null;
  var dataFiles = [];
  var lastHtml = '';
  var lastMd = '';
  var lastDocName = 'report';
  var lastReportMeta = null;

  var VERDICT_ZH_MAP = {{
    'REJECTED BY REVIEWER 0': '审稿人 0 号拒稿',
    'MAJOR REVISION': '建议大修',
    'MINOR REVISION': '建议小修',
    'READY FOR REVIEWER 2': '通过初审，可交审稿人 2 号'
  }};
  function renderReportSummaryBar() {{
    if (!lastReportMeta) return;
    var isZh = uiLang === 'zh';
    var v = isZh ? (VERDICT_ZH_MAP[lastReportMeta.verdict] || lastReportMeta.verdict) : lastReportMeta.verdict;
    document.getElementById('reportSummary').textContent = isZh
      ? v + ' — 评分 ' + lastReportMeta.score + '/100（共 ' + lastReportMeta.total + ' 处问题）'
      : v + ' — Score ' + lastReportMeta.score + '/100 (' + lastReportMeta.total + ' findings)';
  }}

  var docDrop = document.getElementById('docDrop');
  var dataDrop = document.getElementById('dataDrop');
  var docInput = document.getElementById('docInput');
  var dataInput = document.getElementById('dataInput');
  var docTags = document.getElementById('docTags');
  var dataTags = document.getElementById('dataTags');
  var runBtn = document.getElementById('runBtn');
  var statusMsg = document.getElementById('statusMsg');

  function renderTags() {{
    docTags.innerHTML = '';
    if (docFile) {{
      var tag = document.createElement('span');
      tag.className = 'file-tag';
      tag.textContent = docFile.name;
      docTags.appendChild(tag);
    }}
    dataTags.innerHTML = '';
    dataFiles.forEach(function(f, idx) {{
      var tag = document.createElement('span');
      tag.className = 'file-tag';
      tag.textContent = f.name + ' ';
      var rm = document.createElement('button');
      rm.textContent = 'x';
      rm.addEventListener('click', function(ev) {{
        ev.stopPropagation();
        dataFiles.splice(idx, 1);
        renderTags();
      }});
      tag.appendChild(rm);
      dataTags.appendChild(tag);
    }});
    runBtn.disabled = !docFile;
  }}

  function wireDrop(zone, input, onFiles) {{
    zone.addEventListener('click', function() {{ input.click(); }});
    zone.addEventListener('dragover', function(e) {{ e.preventDefault(); zone.classList.add('dragover'); }});
    zone.addEventListener('dragleave', function() {{ zone.classList.remove('dragover'); }});
    zone.addEventListener('drop', function(e) {{
      e.preventDefault();
      zone.classList.remove('dragover');
      if (e.dataTransfer && e.dataTransfer.files) onFiles(e.dataTransfer.files);
    }});
    input.addEventListener('change', function() {{
      if (input.files) onFiles(input.files);
      input.value = '';
    }});
  }}

  wireDrop(docDrop, docInput, function(files) {{
    if (files.length > 0) {{
      docFile = files[0];
      renderTags();
    }}
  }});

  wireDrop(dataDrop, dataInput, function(files) {{
    for (var i = 0; i < files.length; i++) {{
      dataFiles.push(files[i]);
    }}
    renderTags();
  }});

  document.getElementById('clearBtn').addEventListener('click', function() {{
    docFile = null;
    dataFiles = [];
    renderTags();
    statusMsg.textContent = '';
    document.getElementById('reportWrap').style.display = 'none';
  }});

  function fileToBase64(file) {{
    return new Promise(function(resolve, reject) {{
      var reader = new FileReader();
      reader.onload = function() {{
        var s = String(reader.result || '');
        var comma = s.indexOf(',');
        resolve(comma >= 0 ? s.slice(comma + 1) : s);
      }};
      reader.onerror = reject;
      reader.readAsDataURL(file);
    }});
  }}

  runBtn.addEventListener('click', async function() {{
    if (!docFile) return;
    runBtn.disabled = true;
    statusMsg.className = 'status-msg';
    statusMsg.textContent = uiLang === 'zh' ? '正在本地执行确定性审阅...' : 'Running deterministic audit locally...';
    try {{
      var docB64 = await fileToBase64(docFile);
      var dataPayload = [];
      for (var i = 0; i < dataFiles.length; i++) {{
        dataPayload.push({{ name: dataFiles[i].name, content_b64: await fileToBase64(dataFiles[i]) }});
      }}
      var resp = await fetch('/api/audit', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{
          document: {{ name: docFile.name, content_b64: docB64 }},
          data_files: dataPayload,
          profile: document.getElementById('profileSelect').value,
          verify_citations: document.getElementById('verifyCiteChk').checked,
          lang: uiLang
        }})
      }});
      var res = await resp.json();
      if (!resp.ok || !res.ok) {{
        throw new Error(res.error || 'Audit failed');
      }}
      lastHtml = res.html;
      lastMd = res.markdown;
      lastDocName = docFile.name.replace(/\\.[^.]+$/, '');
      lastReportMeta = {{ verdict: res.report.verdict, score: res.report.readiness_score, total: res.report.counts.total }};
      renderReportSummaryBar();
      document.getElementById('reportFrame').srcdoc = lastHtml;
      document.getElementById('reportWrap').style.display = 'block';
      statusMsg.className = 'status-msg status-ok';
      statusMsg.textContent = uiLang === 'zh'
        ? '本地审阅完成，耗时 ' + res.elapsed_ms + ' ms。'
        : 'Audit completed locally in ' + res.elapsed_ms + ' ms.';
    }} catch (err) {{
      statusMsg.className = 'status-msg status-err';
      statusMsg.textContent = 'Error: ' + err.message;
    }} finally {{
      runBtn.disabled = !docFile;
    }}
  }});

  function triggerDownload(filename, content, mime) {{
    var blob = new Blob([content], {{ type: mime }});
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }}

  document.getElementById('downloadHtmlBtn').addEventListener('click', function() {{
    if (lastHtml) triggerDownload(lastDocName + '_reviewer0_report.html', lastHtml, 'text/html;charset=utf-8');
  }});
  document.getElementById('downloadMdBtn').addEventListener('click', function() {{
    if (lastMd) triggerDownload(lastDocName + '_reviewer0_checklist.md', lastMd, 'text/markdown;charset=utf-8');
  }});

  document.getElementById('demoBtn').addEventListener('click', async function() {{
    var demoBtn = document.getElementById('demoBtn');
    demoBtn.disabled = true;
    statusMsg.className = 'status-msg';
    statusMsg.textContent = uiLang === 'zh' ? '正在本地运行内置示例审阅...' : 'Running built-in sample audit locally...';
    try {{
      var resp = await fetch('/api/demo', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{ lang: uiLang }})
      }});
      var res = await resp.json();
      if (!resp.ok || !res.ok) {{
        throw new Error(res.error || 'Demo audit failed');
      }}
      docTags.innerHTML = '';
      var dt = document.createElement('span');
      dt.className = 'file-tag';
      dt.textContent = res.doc_name;
      docTags.appendChild(dt);
      dataTags.innerHTML = '';
      (res.data_names || []).forEach(function(n) {{
        var t = document.createElement('span');
        t.className = 'file-tag';
        t.textContent = n;
        dataTags.appendChild(t);
      }});
      lastHtml = res.html;
      lastMd = res.markdown;
      lastDocName = 'sample_report';
      lastReportMeta = {{ verdict: res.report.verdict, score: res.report.readiness_score, total: res.report.counts.total }};
      renderReportSummaryBar();
      document.getElementById('reportFrame').srcdoc = lastHtml;
      document.getElementById('reportWrap').style.display = 'block';
      statusMsg.className = 'status-msg status-ok';
      statusMsg.textContent = uiLang === 'zh'
        ? '内置示例本地审阅完成，耗时 ' + res.elapsed_ms + ' ms。'
        : 'Built-in demo audited locally in ' + res.elapsed_ms + ' ms.';
    }} catch (err) {{
      statusMsg.className = 'status-msg status-err';
      statusMsg.textContent = 'Error: ' + err.message;
    }} finally {{
      demoBtn.disabled = false;
    }}
  }});

  var uiLang = 'en';
  var initialCfgLang = '{initial_cfg_lang}';
  function applyUiLang(lang, persist) {{
    uiLang = lang === 'zh' ? 'zh' : 'en';
    var isZh = uiLang === 'zh';
    document.getElementById('uiLangBtn').textContent = isZh ? 'EN' : '中文';
    document.getElementById('uiTagline').textContent = isZh
      ? 'v{__version__} · 在「审稿人 2 号」挑刺之前，让本地「审稿人 0 号」先拷打一遍。'
      : 'v{__version__} · Let Reviewer 0 roast your draft before Reviewer 2 does.';
    document.getElementById('uiLocalPill').textContent = isZh ? '仅限本机 · 零 API Key' : 'Localhost-Only · Zero API Key';
    document.querySelector('#docDrop h3').textContent = isZh ? '1. 拖入论文 / 研报' : '1. Drop Manuscript / Report';
    document.querySelector('#docDrop p').textContent = isZh ? '支持 .docx、.md、.txt、.tex、.pdf（点击或拖拽到此处）' : 'Supports .docx, .md, .txt, .tex, .pdf (click or drag here)';
    document.querySelector('#dataDrop h3').textContent = isZh ? '2. 拖入源数据表 / .bib（可选）' : '2. Drop Source Data / .bib (Optional)';
    document.querySelector('#dataDrop p').textContent = isZh ? '支持 .csv、.tsv、.xlsx、.json、.bib（支持多选）' : 'Supports .csv, .tsv, .xlsx, .json, .bib (multiple allowed)';
    document.getElementById('uiProfileLbl').textContent = isZh ? '审阅模式：' : 'Profile:';
    var opts = document.getElementById('profileSelect').options;
    if (opts.length >= 4) {{
      opts[0].textContent = isZh ? '自动识别' : 'Auto-detect';
      opts[1].textContent = isZh ? '学术论文' : 'Academic Paper';
      opts[2].textContent = isZh ? '商业 / 金融研报' : 'Business / Financial Report';
      opts[3].textContent = isZh ? '通用文档' : 'General Document';
    }}
    document.getElementById('uiVerifyLbl').textContent = isZh
      ? '在线核验 DOI / 标题（CrossRef / OpenAlex / arXiv，免费零 Key）'
      : 'Verify DOIs / titles online (CrossRef / OpenAlex / arXiv, free & zero-key)';
    document.getElementById('demoBtn').textContent = isZh ? '一键试玩内置示例' : 'Try Built-in Demo';
    document.getElementById('clearBtn').textContent = isZh ? '清空' : 'Clear';
    document.getElementById('runBtn').textContent = isZh ? '开始本地体检' : 'Run Reviewer0 Audit';
    document.getElementById('downloadHtmlBtn').textContent = isZh ? '下载 HTML 报告' : 'Download HTML Report';
    document.getElementById('downloadMdBtn').textContent = isZh ? '下载 Markdown 清单' : 'Download Markdown Checklist';
    renderReportSummaryBar();
    var frame = document.getElementById('reportFrame');
    if (frame && frame.contentWindow) {{
      try {{
        frame.contentWindow.postMessage({{ type: 'r0-set-lang', lang: uiLang }}, '*');
      }} catch (_e) {{}}
    }}
    if (persist) {{
      try {{ localStorage.setItem('reviewer0_lang', uiLang); }} catch (_e) {{}}
      fetch('/api/config', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{ lang: uiLang }})
      }}).catch(function() {{}});
    }}
  }}
  document.getElementById('uiLangBtn').addEventListener('click', function() {{
    applyUiLang(uiLang === 'en' ? 'zh' : 'en', true);
  }});
  var storedLang = '';
  try {{ storedLang = localStorage.getItem('reviewer0_lang') || ''; }} catch (_e) {{}}
  if (initialCfgLang === 'zh' || initialCfgLang === 'en') {{
    applyUiLang(initialCfgLang, false);
  }} else if (storedLang === 'zh' || storedLang === 'en') {{
    applyUiLang(storedLang, false);
  }} else if ((navigator.language || '').toLowerCase().indexOf('zh') === 0) {{
    applyUiLang('zh', false);
  }}
}})();
</script>
</body>
</html>
"""


class _Reviewer0Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_html(self, status: int, body: str) -> None:
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _is_allowed_local_host(self) -> bool:
        host_hdr = (self.headers.get("Host") or "").strip()
        if not host_hdr:
            return True
        parsed = urlsplit(f"//{host_hdr}")
        return parsed.hostname in {"127.0.0.1", "localhost"}

    def _is_allowed_local_origin(self) -> bool:
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        parsed = urlsplit(origin)
        expected_port = self.server.server_address[1]
        return (
            parsed.scheme == "http"
            and parsed.hostname in {"127.0.0.1", "localhost"}
            and parsed.port == expected_port
        )

    def do_GET(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        if path in {"/", "/index.html"}:
            self._send_html(HTTPStatus.OK, _build_index_html())
            return
        if path == "/health":
            self._send_json(HTTPStatus.OK, {"ok": True, "version": __version__})
            return
        if path == "/api/config":
            self._send_json(HTTPStatus.OK, {"ok": True, "lang": load_global_lang()})
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    def _handle_demo(self) -> None:
        from reviewer0.demo import create_demo_files

        t0 = time.perf_counter()
        req_lang = "auto"
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        if 0 < length <= 4096:
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if isinstance(body, dict) and body.get("lang") in {"auto", "en", "zh"}:
                    req_lang = body["lang"]
            except Exception:
                req_lang = "auto"
        try:
            with tempfile.TemporaryDirectory(prefix="reviewer0_demo_ui_") as tmpdir:
                docx_path, csv_path = create_demo_files(tmpdir)
                document = parse_document(docx_path)
                document.source_path = "examples/sample_report.docx"
                data_sources = load_data_sources([csv_path])
                for ds in data_sources:
                    ds.source_path = "examples/sample_metrics.csv"
                report = run_audit(document, data_sources, profile="academic", lang=req_lang)  # type: ignore[arg-type]
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "elapsed_ms": elapsed_ms,
                        "doc_name": "sample_report.docx",
                        "data_names": ["sample_metrics.csv"],
                        "report": report.to_dict(),
                        "html": render_html(report),
                        "markdown": render_markdown(report),
                    },
                )
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})

    def _handle_config_post(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid Content-Length"})
            return
        if length <= 0 or length > 4096:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid config payload size"})
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("Payload must be a JSON object")
            saved_path = save_global_lang(str(body.get("lang", "")))
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "lang": load_global_lang(), "config_path": str(saved_path)},
            )
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})

    def do_POST(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        if path not in {"/api/audit", "/api/demo", "/api/config"}:
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})
            return
        if not self._is_allowed_local_host() or not self._is_allowed_local_origin():
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"ok": False, "error": "Cross-origin or non-local requests are forbidden."},
            )
            return
        if path == "/api/config":
            self._handle_config_post()
            return
        if path == "/api/demo":
            self._handle_demo()
            return

        t0 = time.perf_counter()
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid Content-Length"})
            return

        if length <= 0 or length > MAX_PAYLOAD_BYTES:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {
                    "ok": False,
                    "error": f"Payload size must be between 1 byte and {MAX_PAYLOAD_BYTES // (1024 * 1024)} MB.",
                },
            )
            return

        try:
            body_bytes = self.rfile.read(length)
            payload = json.loads(body_bytes.decode("utf-8"))
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Malformed JSON payload: {exc}"})
            return

        if not isinstance(payload, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON payload must be an object."})
            return

        doc_obj = payload.get("document")
        if not isinstance(doc_obj, dict) or not doc_obj.get("name") or not doc_obj.get("content_b64"):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": "Missing 'document' with name and content_b64."},
            )
            return

        profile = str(payload.get("profile") or "auto")
        if profile not in VALID_PROFILES:
            profile = "auto"
        req_lang = str(payload.get("lang") or "auto")
        if req_lang not in {"auto", "en", "zh"}:
            req_lang = "auto"
        verify_citations = bool(payload.get("verify_citations", False))

        doc_name = _safe_filename(str(doc_obj["name"]), "draft.md")
        if Path(doc_name).suffix.lower() not in ALLOWED_DOC_EXTS:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": f"Unsupported document type: {doc_name}. Use .docx, .md, or .txt."},
            )
            return

        try:
            doc_bytes = base64.b64decode(doc_obj["content_b64"], validate=True)
        except (binascii.Error, ValueError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Invalid base64 document payload: {exc}"})
            return

        try:
            with tempfile.TemporaryDirectory(prefix="reviewer0_ui_") as tmpdir:
                tmp_root = Path(tmpdir)
                doc_path = tmp_root / doc_name
                doc_path.write_bytes(doc_bytes)

                data_paths: list[Path] = []
                data_names: list[str] = []
                bib_paths: list[Path] = []
                for idx, item in enumerate(payload.get("data_files") or []):
                    if not isinstance(item, dict) or not item.get("name") or not item.get("content_b64"):
                        continue
                    d_name = _safe_filename(str(item["name"]), f"data_{idx}.csv")
                    if Path(d_name).suffix.lower() not in ALLOWED_DATA_EXTS:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": f"Unsupported data file type: {d_name}."},
                        )
                        return
                    try:
                        d_bytes = base64.b64decode(item["content_b64"], validate=True)
                    except (binascii.Error, ValueError) as exc:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": f"Invalid base64 data payload for {d_name}: {exc}"},
                        )
                        return
                    if Path(d_name).suffix.lower() == ".bib":
                        b_path = tmp_root / d_name
                        b_path.write_bytes(d_bytes)
                        bib_paths.append(b_path)
                    else:
                        d_path = tmp_root / f"data_{idx}_{d_name}"
                        d_path.write_bytes(d_bytes)
                        data_paths.append(d_path)
                        data_names.append(d_name)

                if Path(doc_name).suffix.lower() in {".tex", ".latex"} and bib_paths:
                    from reviewer0.parsers.latex_parser import parse_latex

                    extra_bibs = [bp.read_text(encoding="utf-8-sig", errors="replace") for bp in bib_paths]
                    document = parse_latex(doc_path, extra_bib_texts=extra_bibs)
                else:
                    document = parse_document(doc_path)
                document.source_path = doc_name
                data_sources = []
                for d_path, friendly_name in zip(data_paths, data_names, strict=True):
                    for ds in load_data_sources([d_path]):
                        ds.source_path = friendly_name
                        data_sources.append(ds)

                report = run_audit(
                    document,
                    data_sources,
                    profile=profile,  # type: ignore[arg-type]
                    verify_citations=verify_citations,
                    lang=req_lang,  # type: ignore[arg-type]
                )
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "elapsed_ms": elapsed_ms,
                        "report": report.to_dict(),
                        "html": render_html(report),
                        "markdown": render_markdown(report),
                    },
                )
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})


def create_server(port: int = 8765) -> ThreadingHTTPServer:
    """Create a localhost-only Reviewer0 UI HTTP server."""
    return ThreadingHTTPServer((LOCAL_HOST, port), _Reviewer0Handler)


def run_ui_server(*, port: int = 8765, open_browser: bool = True) -> int:
    server = create_server(port=port)
    actual_port = server.server_address[1]
    url = f"http://{LOCAL_HOST}:{actual_port}/"
    print(f"Reviewer0 Local Workbench running at {url} (Press Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nReviewer0 Local Workbench stopped.")
    finally:
        server.server_close()
    return 0
