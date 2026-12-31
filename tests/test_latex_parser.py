"""Tests for native LaTeX (.tex) and BibTeX (.bib) parser and full engine integration."""

from __future__ import annotations

from pathlib import Path

from reviewer0.cli import main
from reviewer0.engines.base import run_audit
from reviewer0.models import Severity
from reviewer0.parsers import parse_document
from reviewer0.parsers.data_loader import load_data_sources
from reviewer0.parsers.latex_parser import parse_bibtex_text, parse_latex_text


def test_latex_sections_comments_appendix_and_input_cycle(tmp_path: Path) -> None:
    sec_a = tmp_path / "sec_a.tex"
    sec_b = tmp_path / "sec_b.tex"
    sec_a.write_text(
        "\\section{Introduction}\n"
        "Growth was 15\\% in 2024. % hidden comment with TBD and Table 9\n"
        "\\input{sec_b}\n",
        encoding="utf-8",
    )
    # Cycle back to sec_a must not loop infinitely
    sec_b.write_text(
        "\\subsection{Background}\n"
        "\\input{sec_a}\n"
        "See Table~\\ref{tab:app}.\n"
        "\\appendix\n"
        "\\begin{table}[h]\n"
        "\\caption{Appendix Robustness}\n"
        "\\label{tab:app}\n"
        "\\begin{tabular}{lc}\n"
        "\\toprule\nModel & Score \\\\\n\\midrule\nOLS & 0.51 \\\\\n\\bottomrule\n"
        "\\end{tabular}\n"
        "\\end{table}\n",
        encoding="utf-8",
    )
    doc = parse_document(sec_a)
    assert doc.doc_type == "latex"
    assert len(doc.tables) == 1
    assert doc.tables[0].table_id == "A1"
    # Commented-out TBD must NOT appear in parsed paragraphs
    assert all("TBD" not in p.text for p in doc.paragraphs)
    report = run_audit(doc, profile="academic")
    assert [f for f in report.findings if f.rule_id in {"STYLE-003", "CITE-001"}] == []


def test_latex_table_math_reconcile_and_style002(tmp_path: Path) -> None:
    csv_path = tmp_path / "metrics.csv"
    csv_path.write_text("Model,Revenue,Share\nAlpha,100,40%\nBeta,150,60%\n", encoding="utf-8")

    tex_path = tmp_path / "paper.tex"
    tex_path.write_text(
        r"""\documentclass{article}
\begin{document}
\section{Results}
As shown in \autoref{tab:main}, Alpha generated 120 in revenue.
Also see \ref{tab:ghost} and \todo{add robustness discussion}.

\begin{table}[ht]
\caption{Main Revenue Breakdown}
\label{tab:main}
\begin{tabular}{|l|c|c|}
\toprule
Model & Revenue & Share \\
\midrule
Alpha & 100 & 40\% \\
Beta & 150 & 60\% \\
Total & 260 & 100\% \\
\bottomrule
\end{tabular}
\end{table}

\begin{figure}[ht]
\caption{Unused Figure}
\label{fig:unused}
\end{figure}
\end{document}
""",
        encoding="utf-8",
    )
    doc = parse_document(tex_path)
    sources = load_data_sources([csv_path])
    report = run_audit(doc, sources, profile="academic")
    rule_ids = {f.rule_id for f in report.findings}
    assert "MATH-001" in rule_ids   # 100 + 150 != 260
    assert "RECON-001" in rule_ids  # prose 120 vs table 100
    assert "CITE-001" in rule_ids   # dangling \ref{tab:ghost}
    assert "CITE-002" in rule_ids   # orphan fig:unused
    assert "STYLE-002" in rule_ids  # |l|c| vertical rules
    assert "STYLE-003" in rule_ids  # \todo{...}


def test_bibtex_parsing_diacritics_pairing_duplicates_and_zh_i18n(tmp_path: Path) -> None:
    bib_text = r"""
@article{kunsch1989,
  author = {Hans R. K{\"u}nsch},
  title = {{The Jackknife and the Bootstrap for General Stationary Observations}},
  journal = {Annals of Statistics},
  year = {1989},
  doi = {10.1214/aos/1176347265}
}

@article{kunsch1989dup,
  author = {Hans R. K{\"u}nsch},
  title = {The Jackknife and the Bootstrap for General Stationary Observations},
  journal = {Annals of Statistics},
  year = {1989},
  doi = {10.1214/aos/1176347265}
}

@misc{arxiv2024,
  author = {Jane Doe},
  title = {Deterministic Audits for LaTeX Papers},
  year = {2024},
  eprint = {2401.12345},
  archivePrefix = {arXiv}
}
"""
    refs = parse_bibtex_text(bib_text)
    assert len(refs) == 3
    assert refs[0].cite_key == "kunsch1989"
    assert "ü" in refs[0].raw_text
    assert refs[0].doi == "10.1214/aos/1176347265"
    assert refs[2].arxiv_id == "2401.12345"

    tex_path = tmp_path / "refs_test.tex"
    bib_path = tmp_path / "refs.bib"
    bib_path.write_text(bib_text, encoding="utf-8")
    tex_path.write_text(
        "\\section{Literature}\n"
        "We follow \\citet{kunsch1989} and \\citep{ghost2025}.\n"
        "\\bibliography{refs}\n",
        encoding="utf-8",
    )
    doc = parse_document(tex_path)
    report = run_audit(doc, profile="academic", lang="zh")
    c3 = [f for f in report.findings if f.rule_id == "CITE-003"]
    crits = [f for f in c3 if f.severity == Severity.CRITICAL]
    warns = [f for f in c3 if f.severity == Severity.WARNING]
    assert len(crits) == 1
    assert "ghost2025" in crits[0].message
    assert "BibTeX" in crits[0].title
    assert len(warns) == 2  # kunsch1989dup and arxiv2024 uncited
    c6 = [f for f in report.findings if f.rule_id == "CITE-006"]
    assert len(c6) == 1  # duplicate DOI


def test_latex_clean_booktabs_and_inline_thebibliography() -> None:
    tex = r"""
\section{Intro}
We build on \cite{smith2024}. See \autoref{tab:clean}.

\begin{table}[h]
\caption{Clean Booktabs Table}
\label{tab:clean}
\begin{tabular}{lcc}
\toprule
Model & Coef & p-value \\
\midrule
OLS & $0.452^{***}$ & $< 0.001$ \\
\bottomrule
\end{tabular}
\begin{tablenotes}
\item Note: * p < 0.05, ** p < 0.01, *** p < 0.001.
\end{tablenotes}
\end{table}

\begin{thebibliography}{9}
\bibitem{smith2024} Smith, J. (2024). Clean Empirical Auditing. Journal of Testing.
\end{thebibliography}
"""
    doc = parse_latex_text(tex)
    assert len(doc.references) == 1
    assert doc.references[0].cite_key == "smith2024"
    report = run_audit(doc, profile="academic")
    assert report.critical_count == 0
    assert report.warning_count == 0


def test_cli_audit_tex_with_explicit_bib_and_csv(tmp_path: Path) -> None:
    tex = tmp_path / "draft.tex"
    bib = tmp_path / "custom.bib"
    csv = tmp_path / "data.csv"
    out_json = tmp_path / "out.json"
    bib.write_text(
        "@article{a2024, author={A. Author}, title={A Clean Paper}, year={2024}}\n",
        encoding="utf-8",
    )
    csv.write_text("Model,Acc\nRF,0.85\n", encoding="utf-8")
    tex.write_text(
        "\\section{Results}\nWe cite \\cite{a2024}. In Table~\\ref{tab:r}, RF achieves 85\\%.\n"
        "\\begin{table}[h]\\caption{Acc}\\label{tab:r}\n"
        "\\begin{tabular}{lc}\\toprule Model & Acc \\\\ \\midrule RF & 85\\% \\\\ \\bottomrule\\end{tabular}\n"
        "\\end{table}\n",
        encoding="utf-8",
    )
    code = main(["audit", str(tex), "--data", str(bib), str(csv), "--json", str(out_json), "--no-color"])
    assert code == 0
    assert out_json.exists()


def test_latex_blocks_parent_directory_path_traversal(tmp_path: Path) -> None:
    secret = tmp_path / "secret.tex"
    secret.write_text("TOP_SECRET_TOKEN_XYZ\n", encoding="utf-8")
    secret_bib = tmp_path / "secret.bib"
    secret_bib.write_text(
        "@article{leak2026, author={Leak}, title={TOP_SECRET_BIB_TOKEN}, year={2026}}\n",
        encoding="utf-8",
    )
    sub = tmp_path / "project"
    sub.mkdir()
    main_tex = sub / "main.tex"
    main_tex.write_text(
        "\\section{Intro}\n\\input{../secret.tex}\n\\bibliography{../secret}\n",
        encoding="utf-8",
    )
    doc = parse_document(main_tex)
    assert all("TOP_SECRET_TOKEN_XYZ" not in p.text for p in doc.paragraphs)
    assert all("TOP_SECRET_BIB_TOKEN" not in r.raw_text for r in doc.references)
