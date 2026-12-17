"""Shared pieces for the review agents: the finding format and cleaning of model output."""

from __future__ import annotations

from dataclasses import dataclass

SEVERITIES = ("critical", "high", "medium", "low")
SEVERITY_ORDER = {severity: i for i, severity in enumerate(SEVERITIES)}
LANGUAGE_NAMES = {"python": "Python", "java": "Java"}


@dataclass
class Finding:
    id: str
    agent: str          # "quality" or "security"
    category: str
    line: int | None
    severity: str       # critical, high, medium or low
    title: str
    explanation: str
    suggestion: str
    owasp: str | None = None
    cwe: str | None = None  # e.g. "CWE-89", set by the severity rules for known vulnerability types


def number_lines(code: str) -> str:
    """Prefix each line with its number, so the model can refer to lines."""
    return "\n".join(f"{n:4d} | {text}" for n, text in enumerate(code.splitlines(), start=1))


def parse_findings(data: dict, agent: str) -> list[Finding]:
    """Turn the model's JSON into Finding objects, fixing values that are missing or wrong."""
    items = data.get("findings", []) if isinstance(data, dict) else []
    findings: list[Finding] = []
    for i, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        severity = str(item.get("severity", "low")).lower()
        if severity not in SEVERITIES:
            severity = "low"
        line = item.get("line")
        owasp = str(item.get("owasp", "")).strip() or None
        findings.append(
            Finding(
                id=f"{agent[0].upper()}-{i:03d}",
                agent=agent,
                category=str(item.get("category", "General"))[:100],
                line=line if isinstance(line, int) and line > 0 else None,
                severity=severity,
                title=str(item.get("title", "Untitled"))[:200],
                explanation=str(item.get("explanation", "")),
                suggestion=str(item.get("suggestion", "")),
                owasp=owasp,
            )
        )
    return findings
