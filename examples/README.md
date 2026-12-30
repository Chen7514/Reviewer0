# Reviewer0 Demo Files

This directory contains a realistic pre-submission manuscript pair with planted real-world errors across all four Reviewer0 engines:

- `sample_report.docx` — Word manuscript with arithmetic, reconciliation, citation, and OOXML draft-hygiene defects.
- `sample_metrics.csv` — Matching ground-truth model metrics table.

## Run It Yourself

```bash
r0 audit examples/sample_report.docx --data examples/sample_metrics.csv --out _tmp_report.html
```

Or regenerate the demo bundle and outputs in a fresh folder:

```bash
r0 demo --out-dir ./reviewer0_demo
```
