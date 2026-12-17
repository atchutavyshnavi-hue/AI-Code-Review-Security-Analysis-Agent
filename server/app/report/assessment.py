"""Remediation roadmap and overall code quality assessment, used by the PDF report.

No LLM is used: everything is derived from the review findings, so the report can always
be produced, even when the AI quota is used up.
"""

from __future__ import annotations

from app.agents.pr_summary import SECTION_LABELS, build_summary, section_of
from app.agents.review import SEVERITIES, SEVERITY_ORDER

PHASES = [
    ("Phase 1: Fix immediately", "Before merge",
     "Errors that stop the code from running and critical vulnerabilities. Do not merge until these are fixed."),
    ("Phase 2: Fix before release", "Before the next release",
     "Remaining security issues and high-severity runtime risks."),
    ("Phase 3: Improve reliability", "Next sprint",
     "Runtime risks that can fail on some inputs."),
    ("Phase 4: Clean up", "Planned maintenance",
     "Suggestions on style, naming and design. Plan them into normal work."),
]

# Severity definitions used in the report (the same rubric the agents are given).
SEVERITY_DEFINITIONS = [
    ("critical", "An attacker can run code or commands, read or change data, or take over accounts; "
                 "or the code does not run.", "Fix before merge"),
    ("high", "A serious vulnerability, or a bug that gives wrong results or crashes in normal use.",
     "Fix before release"),
    ("medium", "A weakness that needs extra conditions to be exploited, or a problem that makes bugs likely.",
     "Fix in the next sprint"),
    ("low", "Style, naming or a minor improvement with no direct risk.", "Planned maintenance"),
]

SECTION_PREFIX = {"errors": "ERR", "security": "SEC", "runtime": "RUN", "suggestions": "SUG"}


def report_ids(findings: list[dict]) -> dict[int, str]:
    """Report IDs (SEC-01, ERR-01, ...) for the findings, numbered per section in list order.
    Keyed by the finding's position in the list."""
    counters: dict[str, int] = {}
    ids = {}
    order = sorted(range(len(findings)), key=lambda i: (
        list(SECTION_PREFIX).index(section_of(findings[i])),
        SEVERITY_ORDER.get(findings[i].get("severity"), 9), findings[i].get("line") or 0))
    for i in order:
        prefix = SECTION_PREFIX[section_of(findings[i])]
        counters[prefix] = counters.get(prefix, 0) + 1
        ids[i] = f"{prefix}-{counters[prefix]:02d}"
    return ids


def phase_of(finding: dict) -> int:
    section = section_of(finding)
    severity = finding.get("severity")
    if section == "errors" or (section == "security" and severity == "critical"):
        return 0
    if section == "security" or (section == "runtime" and severity in ("critical", "high")):
        return 1
    if section == "runtime":
        return 2
    return 3


def build_roadmap(findings: list[dict]) -> list[dict]:
    """Group the findings into ordered phases. Empty phases are left out."""
    phases = [{"title": t, "timeframe": tf, "description": d, "items": []} for t, tf, d in PHASES]
    ids = report_ids(findings)
    position = {id(f): i for i, f in enumerate(findings)}
    ordered = sorted(findings, key=lambda f: (SEVERITY_ORDER.get(f.get("severity"), 9), f.get("line") or 0))
    for f in ordered:
        phases[phase_of(f)]["items"].append({
            "id": ids[position[id(f)]],
            "severity": f.get("severity"),
            "type": SECTION_LABELS[section_of(f)],
            "line": f.get("line"),
            "title": f.get("title"),
            "action": f.get("suggestion"),
        })
    return [p for p in phases if p["items"]]


SECURITY_RATING = {None: "Strong", "low": "Good", "medium": "Fair", "high": "Weak", "critical": "Critical risk"}


def _worst(findings: list[dict]) -> str | None:
    severities = [f.get("severity") for f in findings if f.get("severity") in SEVERITIES]
    return min(severities, key=SEVERITIES.index) if severities else None


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


def _count_rating(n: int, good: int, fair: int) -> str:
    if n == 0:
        return "Strong"
    if n <= good:
        return "Good"
    if n <= fair:
        return "Fair"
    return "Weak"


def assess(report: dict) -> dict:
    """Overall assessment: health, score, a verdict and a rating for four quality dimensions."""
    findings = report.get("findings") or []
    summary = build_summary(report)
    by_section = {k: [f for f in findings if section_of(f) == k] for k in ("errors", "security", "runtime", "suggestions")}

    dimensions = [
        ("Correctness", "Pass" if not by_section["errors"] else "Fail",
         "Compiles and parses." if not by_section["errors"]
         else f"{plural(len(by_section['errors']), 'error')} {'stops' if len(by_section['errors']) == 1 else 'stop'} the code from running."),
        ("Security", SECURITY_RATING[_worst(by_section["security"])],
         f"{plural(len(by_section['security']), 'vulnerability', 'vulnerabilities')}; worst: {_worst(by_section['security']) or 'none'}."),
        ("Reliability", _count_rating(len(by_section["runtime"]), 1, 3),
         f"{plural(len(by_section['runtime']), 'runtime risk')} in error handling."),
        ("Maintainability", _count_rating(len(by_section["suggestions"]), 3, 6),
         f"{plural(len(by_section['suggestions']), 'suggestion')} on style, naming and design."),
    ]

    if report.get("syntax_error"):
        # The analysis agents did not run, so only correctness can be rated.
        dimensions = [dimensions[0]] + [(name, "Not checked", "Skipped until the code parses.")
                                        for name, _, _ in dimensions[1:]]

    critical_security = sum(1 for f in by_section["security"] if f.get("severity") == "critical")
    if report.get("syntax_error") or by_section["errors"]:
        verdict = "Not ready to merge: the code does not run. Fix the errors in Phase 1 first."
    elif critical_security:
        verdict = f"Not ready to merge: fix {plural(critical_security, 'critical security issue')} first."
    elif by_section["security"]:
        verdict = "Needs changes: fix the security issues before release."
    elif by_section["runtime"]:
        verdict = "Acceptable with changes: handle the runtime risks."
    elif by_section["suggestions"]:
        verdict = "Ready to merge; the suggestions can be handled later."
    else:
        verdict = "Ready to merge: no issues were found."

    return {
        "health": summary["health"],
        "score": summary["score"],
        "verdict": verdict,
        "overview": summary["overview"],
        "dimensions": [{"name": n, "rating": r, "detail": d} for n, r, d in dimensions],
        "summary": summary,
    }


def severity_matrix(findings: list[dict]) -> dict[str, dict[str, int]]:
    """Counts by severity (rows) and section (columns)."""
    matrix = {s: {"errors": 0, "security": 0, "runtime": 0, "suggestions": 0} for s in SEVERITIES}
    for f in findings:
        if f.get("severity") in matrix:
            matrix[f["severity"]][section_of(f)] += 1
    return matrix
