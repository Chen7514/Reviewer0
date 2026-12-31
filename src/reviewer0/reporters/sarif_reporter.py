"""SARIF 2.1.0 reporter for GitHub Code Scanning / CI integration."""

from __future__ import annotations

import json
from typing import Any

from reviewer0 import __version__
from reviewer0.models import AuditReport, Severity
from reviewer0.rules_catalog import RULES_CATALOG

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"

_LEVEL_MAP = {
    Severity.CRITICAL: "error",
    Severity.WARNING: "warning",
    Severity.INFO: "note",
}


def render_sarif(report: AuditReport) -> str:
    """Serialize an AuditReport as OASIS SARIF 2.1.0 JSON."""
    rules_payload: list[dict[str, Any]] = [
        {
            "id": r["rule_id"],
            "name": r["name"],
            "shortDescription": {"text": r["name"]},
            "fullDescription": {"text": r["summary"]},
            "defaultConfiguration": {
                "level": _LEVEL_MAP.get(Severity(r["default_severity"]), "warning")
            },
        }
        for r in RULES_CATALOG
    ]

    results_payload: list[dict[str, Any]] = []
    for f in report.findings:
        uri = (f.location.source_file or report.source_path).replace("\\", "/")
        start_line = (f.location.paragraph_index + 1) if f.location.paragraph_index is not None else 1
        results_payload.append(
            {
                "ruleId": f.rule_id,
                "level": _LEVEL_MAP.get(f.severity, "warning"),
                "message": {"text": f"{f.title}: {f.message}"},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": uri},
                            "region": {"startLine": start_line},
                        }
                    }
                ],
                "properties": {
                    "engine": f.engine,
                    "locationShort": f.location.format_short(),
                    "suggestion": f.suggestion,
                },
            }
        )

    sarif: dict[str, Any] = {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "Reviewer0",
                        "version": __version__,
                        "informationUri": "https://github.com/Chen7514/Reviewer0",
                        "rules": rules_payload,
                    }
                },
                "results": results_payload,
            }
        ],
    }
    return json.dumps(sarif, ensure_ascii=False, indent=2) + "\n"


__all__ = ["render_sarif"]
