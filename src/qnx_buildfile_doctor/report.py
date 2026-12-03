"""Finding reporters: human-readable text and machine-readable JSON."""

from __future__ import annotations

import json

from .parser import Finding

__all__ = ["render_text", "render_json", "summarize"]


def summarize(findings: list[Finding]) -> dict[str, int]:
    errors = sum(1 for f in findings if f.severity == "error")
    warnings = sum(1 for f in findings if f.severity == "warning")
    return {"errors": errors, "warnings": warnings, "total": len(findings)}


def render_text(path: str, findings: list[Finding]) -> str:
    lines: list[str] = []
    for f in findings:
        lines.append(f"{path}:{f.line}: {f.severity.upper()} {f.rule}: {f.message}")
        if f.suggestion:
            lines.append(f"    -> {f.suggestion}")
    summary = summarize(findings)
    if findings:
        lines.append(
            f"{path}: {summary['errors']} error(s), "
            f"{summary['warnings']} warning(s)"
        )
    else:
        lines.append(f"{path}: clean — no findings")
    return "\n".join(lines)


def render_json(path: str, findings: list[Finding]) -> str:
    return json.dumps(
        {
            "file": path,
            "summary": summarize(findings),
            "findings": [f.to_dict() for f in findings],
        },
        indent=2,
    )
