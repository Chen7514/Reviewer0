"""Evaluate Reviewer0 on the 60-manuscript bilingual planted-fault benchmark."""

from __future__ import annotations

import json
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from benchmarks.generator import BenchmarkCase, generate_benchmark_suite
from reviewer0.engines.base import run_audit
from reviewer0.models import Severity
from reviewer0.parsers import parse_document
from reviewer0.parsers.data_loader import load_data_sources


def evaluate_suite(cases: list[BenchmarkCase], corpus_root: Path) -> dict[str, Any]:
    tp_total = 0
    fp_total = 0
    fn_total = 0

    rule_tp: Counter[str] = Counter()
    rule_fp: Counter[str] = Counter()
    rule_fn: Counter[str] = Counter()

    clean_total = 0
    clean_fp_docs = 0
    failures: list[dict[str, Any]] = []

    for case in cases:
        doc_path = corpus_root / case.doc_relpath
        data_paths = [corpus_root / p for p in case.data_relpaths]
        doc = parse_document(doc_path)
        sources = load_data_sources(data_paths) if data_paths else []
        report = run_audit(doc, sources, profile=case.profile)  # type: ignore[arg-type]

        # Exclude CITE-005 INFO bibliography composition summary (informational metric, not an error)
        obs_counts: Counter[str] = Counter(
            f.rule_id
            for f in report.findings
            if not (f.rule_id == "CITE-005" and f.severity == Severity.INFO)
        )
        exp_counts: Counter[str] = Counter(case.expected_rules)

        if case.is_clean_control:
            clean_total += 1
            if sum(obs_counts.values()) > 0:
                clean_fp_docs += 1

        all_rules = set(obs_counts.keys()) | set(exp_counts.keys())
        case_fp = 0
        case_fn = 0
        for r in all_rules:
            o = obs_counts[r]
            e = exp_counts[r]
            tp = min(o, e)
            fp = max(0, o - e)
            fn = max(0, e - o)
            tp_total += tp
            fp_total += fp
            fn_total += fn
            rule_tp[r] += tp
            rule_fp[r] += fp
            rule_fn[r] += fn
            case_fp += fp
            case_fn += fn

        if case_fp > 0 or case_fn > 0:
            failures.append(
                {
                    "case_id": case.case_id,
                    "expected": dict(exp_counts),
                    "observed": dict(obs_counts),
                    "description": case.description,
                }
            )

    precision = tp_total / (tp_total + fp_total) if (tp_total + fp_total) else 1.0
    recall = tp_total / (tp_total + fn_total) if (tp_total + fn_total) else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    clean_fpr = clean_fp_docs / clean_total if clean_total else 0.0

    per_rule: dict[str, dict[str, Any]] = {}
    for r in sorted(set(rule_tp) | set(rule_fp) | set(rule_fn)):
        tp, fp, fn = rule_tp[r], rule_fp[r], rule_fn[r]
        p = tp / (tp + fp) if (tp + fp) else 1.0
        rec = tp / (tp + fn) if (tp + fn) else 1.0
        per_rule[r] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(p, 4),
            "recall": round(rec, 4),
        }

    by_category: dict[str, int] = defaultdict(int)
    for c in cases:
        by_category[c.category] += 1

    return {
        "total_cases": len(cases),
        "faulty_cases": len(cases) - clean_total,
        "clean_control_cases": clean_total,
        "by_category": dict(by_category),
        "tp": tp_total,
        "fp": fp_total,
        "fn": fn_total,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "clean_fp_docs": clean_fp_docs,
        "clean_fpr": round(clean_fpr, 4),
        "gates": {
            "precision_gte_0.92": precision >= 0.92,
            "recall_gte_0.90": recall >= 0.90,
            "clean_fpr_lte_0.05": clean_fpr <= 0.05,
        },
        "per_rule": per_rule,
        "mismatches": failures,
    }


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="reviewer0_bench_") as tmp:
        corpus_root = Path(tmp)
        cases = generate_benchmark_suite(corpus_root, seed=42)
        metrics = evaluate_suite(cases, corpus_root)

    out_path = Path(__file__).resolve().parent / "latest_results.json"
    out_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 70)
    print(f"Reviewer0 Benchmark Results ({metrics['total_cases']} Bilingual Manuscripts)")
    print("=" * 70)
    print(f"Faulty Cases       : {metrics['faulty_cases']}  | Clean Controls: {metrics['clean_control_cases']}")
    print(f"TP / FP / FN       : {metrics['tp']} / {metrics['fp']} / {metrics['fn']}")
    print(f"Precision          : {metrics['precision'] * 100:.2f}%  (gate >= 92.0%)")
    print(f"Recall             : {metrics['recall'] * 100:.2f}%  (gate >= 90.0%)")
    print(f"F1 Score           : {metrics['f1'] * 100:.2f}%")
    print(f"Clean Control FPR  : {metrics['clean_fpr'] * 100:.2f}%  ({metrics['clean_fp_docs']}/{metrics['clean_control_cases']}, gate <= 5.0%)")
    print("-" * 70)
    print(f"{'Rule ID':<12} {'TP':>4} {'FP':>4} {'FN':>4} {'Prec':>8} {'Recall':>8}")
    for rule_id, stats in metrics["per_rule"].items():
        print(
            f"{rule_id:<12} {stats['tp']:>4} {stats['fp']:>4} {stats['fn']:>4} "
            f"{stats['precision'] * 100:>7.1f}% {stats['recall'] * 100:>7.1f}%"
        )

    if metrics["mismatches"]:
        print("-" * 70)
        print("Mismatched cases:")
        for m in metrics["mismatches"]:
            print(f"  - {m['case_id']}: expected={m['expected']}, observed={m['observed']} ({m['description']})")

    all_passed = all(metrics["gates"].values())
    print("=" * 70)
    print(f"BENCHMARK GATES: {'PASS' if all_passed else 'FAIL'}")
    print(f"Saved report to: {out_path}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
