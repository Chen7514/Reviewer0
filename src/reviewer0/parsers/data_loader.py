"""Lightweight tabular data loader (.csv, .tsv, .xlsx, .json) with Decimal statistics."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from reviewer0.extractors.numbers import parse_cell_number
from reviewer0.models import ColumnStats, DataSourceIR


def _compute_column_stats(headers: list[str], rows: list[dict[str, str]]) -> dict[str, ColumnStats]:
    stats: dict[str, ColumnStats] = {}
    total_rows = len(rows)

    for col in headers:
        non_null = 0
        nums: list[Decimal] = []
        for r in rows:
            raw = (r.get(col) or "").strip()
            if raw:
                non_null += 1
                parsed = parse_cell_number(raw)
                if parsed is not None and not parsed.is_inequality:
                    nums.append(parsed.value)

        if nums:
            nums_sorted = sorted(nums)
            n = len(nums_sorted)
            total = sum(nums_sorted, Decimal("0"))
            mean = total / Decimal(n)
            if n % 2 == 1:
                median = nums_sorted[n // 2]
            else:
                median = (nums_sorted[n // 2 - 1] + nums_sorted[n // 2]) / Decimal("2")
            if n >= 2:
                var = sum((x - mean) ** 2 for x in nums_sorted) / Decimal(n - 1)
                std = var.sqrt() if var >= 0 else Decimal("0")
            else:
                std = Decimal("0")

            stats[col] = ColumnStats(
                name=col,
                count=total_rows,
                non_null_count=non_null,
                numeric_count=n,
                total=total,
                mean=mean,
                median=median,
                std=std,
                min_val=nums_sorted[0],
                max_val=nums_sorted[-1],
            )
        else:
            stats[col] = ColumnStats(
                name=col,
                count=total_rows,
                non_null_count=non_null,
                numeric_count=0,
            )
    return stats


def _load_csv(path: Path, delimiter: str = ",") -> list[DataSourceIR]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        headers = [h.strip() for h in (reader.fieldnames or []) if h is not None]
        rows: list[dict[str, str]] = []
        for raw_row in reader:
            cleaned = {
                (k.strip() if k is not None else ""): (v.strip() if v is not None else "")
                for k, v in raw_row.items()
            }
            if any(cleaned.values()):
                rows.append(cleaned)
    return [
        DataSourceIR(
            source_path=str(path),
            sheet_name=None,
            headers=headers,
            rows=rows,
            numeric_columns=_compute_column_stats(headers, rows),
        )
    ]


def _load_xlsx(path: Path) -> list[DataSourceIR]:
    wb = load_workbook(filename=str(path), data_only=True, read_only=True)
    sources: list[DataSourceIR] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            iter_rows = ws.iter_rows(values_only=True)
            header_row: tuple[Any, ...] | None = None
            for row in iter_rows:
                if any(v is not None and str(v).strip() for v in row):
                    header_row = row
                    break
            if not header_row:
                continue
            headers = [
                str(v).strip() if v is not None and str(v).strip() else f"col_{i}"
                for i, v in enumerate(header_row)
            ]
            rows: list[dict[str, str]] = []
            for row in iter_rows:
                if not any(v is not None and str(v).strip() for v in row):
                    continue
                row_dict = {
                    headers[i]: (str(row[i]).strip() if i < len(row) and row[i] is not None else "")
                    for i in range(len(headers))
                }
                rows.append(row_dict)
            sources.append(
                DataSourceIR(
                    source_path=str(path),
                    sheet_name=sheet_name,
                    headers=headers,
                    rows=rows,
                    numeric_columns=_compute_column_stats(headers, rows),
                )
            )
    finally:
        wb.close()
    return sources


def _load_json(path: Path) -> list[DataSourceIR]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    records: list[dict[str, Any]] = []
    if isinstance(data, list) and all(isinstance(x, dict) for x in data):
        records = data
    elif isinstance(data, dict):
        # Support {"rows": [...]} or flat dict of scalar metrics
        if "rows" in data and isinstance(data["rows"], list):
            records = [x for x in data["rows"] if isinstance(x, dict)]
        else:
            records = [{"metric": str(k), "value": str(v)} for k, v in data.items()]
    if not records:
        return []
    headers: list[str] = []
    for rec in records:
        for k in rec:
            ks = str(k).strip()
            if ks not in headers:
                headers.append(ks)
    rows = [
        {h: ("" if rec.get(h) is None else str(rec.get(h)).strip()) for h in headers}
        for rec in records
    ]
    return [
        DataSourceIR(
            source_path=str(path),
            sheet_name=None,
            headers=headers,
            rows=rows,
            numeric_columns=_compute_column_stats(headers, rows),
        )
    ]


def load_data_sources(paths: list[str | Path]) -> list[DataSourceIR]:
    """Load one or more external tabular data files (.csv, .tsv, .xlsx, .json)."""
    results: list[DataSourceIR] = []
    for raw_path in paths:
        p = Path(raw_path)
        if not p.exists():
            raise FileNotFoundError(f"Data source not found: {p}")
        suffix = p.suffix.lower()
        if suffix == ".csv":
            results.extend(_load_csv(p, delimiter=","))
        elif suffix == ".tsv":
            results.extend(_load_csv(p, delimiter="\t"))
        elif suffix in {".xlsx", ".xlsm"}:
            results.extend(_load_xlsx(p))
        elif suffix == ".json":
            results.extend(_load_json(p))
        else:
            raise ValueError(
                f"Unsupported data format '{suffix}'. Supported: .csv, .tsv, .xlsx, .json"
            )
    return results
