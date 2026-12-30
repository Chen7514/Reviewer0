"""Stable v1 JSON serializer for AuditReport."""

from __future__ import annotations

import json

from reviewer0.models import AuditReport


def render_json(report: AuditReport, *, indent: int = 2) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=indent)
