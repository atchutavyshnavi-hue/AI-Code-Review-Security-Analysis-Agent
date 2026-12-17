"""PR Summary Agent: turns a review report into a pull-request style summary.

It does not call an LLM. The summary is built from the findings, so it still works
when the Gemini and Groq quotas are used up.
"""

from __future__ import annotations

from app.agents.review import SEVERITIES, SEVERITY_ORDER

# Errors first, then security, runtime risks and suggestions.
SECTION_PRIORITY = {"errors": 0, "security": 1, "runtime": 2, "suggestions": 3}
SECTION_LABELS = {"errors": "Error", "security": "Security", "runtime": "Runtime risk", "suggestions": "Suggestion"}


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


def section_of(finding: dict) -> str:
    """The same grouping the portal uses for its sections."""
    if finding.get("agent") in ("syntax", "compile"):
        return "errors"
    if finding.get("agent") == "security":
        return "security"
    if finding.get("category") == "Error Handling":
        return "runtime"
    return "suggestions"


def health_label(score: int | None, blocked: bool) -> str:
    """Overall code health: blocked means the code does not parse or has errors."""
    if blocked:
        return "Not ready"
    if score is None:
        return "Not scored"
    if score >= 90:
        return "Good"
    if score >= 70:
        return "Needs attention"
    if score >= 40:
        return "Poor"
    return "Critical"


def build_summary(report: dict) -> dict:
    """Summarise a review report (the JSON returned by POST /api/reviews)."""
    findings = report.get("findings") or []
    score = report.get("score")
    # Severity counts leave out suggestions, so they show errors, security and runtime risks only.
    counts = {
        s: sum(1 for f in findings if f.get("severity") == s and section_of(f) != "suggestions")
        for s in SEVERITIES
    }
    has_syntax_error = bool(report.get("syntax_error"))

    sections = {"errors": 0, "security": 0, "runtime": 0, "suggestions": 0}
    for finding in findings:
        sections[section_of(finding)] += 1

    # Suggestions are left out of the summary sentence; they stay in the fix list.
    total = len(findings) - sections["suggestions"]
    if has_syntax_error:
        overview = "The code does not parse. Fix the syntax error first; the code is not scored until it parses."
    elif total == 0 and sections["suggestions"] == 0:
        overview = "No issues were found in this code."
    elif total == 0:
        overview = f"No errors, security issues or runtime risks. {plural(sections['suggestions'], 'suggestion')} to consider."
    else:
        parts = [
            f"{plural(total, 'finding')}: {counts.get('critical', 0)} critical, {counts.get('high', 0)} high, "
            f"{counts.get('medium', 0)} medium and {counts.get('low', 0)} low."
        ]
        if sections["errors"]:
            parts.append(f"{plural(sections['errors'], 'error')} {'stops' if sections['errors'] == 1 else 'stop'} the code from running.")
        if sections["security"]:
            parts.append(f"{plural(sections['security'], 'security issue')} {'needs' if sections['security'] == 1 else 'need'} attention before release.")
        overview = " ".join(parts)

    ordered = sorted(
        findings,
        key=lambda f: (
            SECTION_PRIORITY[section_of(f)],
            SEVERITY_ORDER.get(f.get("severity"), len(SEVERITIES)),
            f.get("line") or 0,
        ),
    )
    fix_list = [
        {
            "priority": i,
            "severity": f.get("severity"),
            "type": SECTION_LABELS[section_of(f)],
            "line": f.get("line"),
            "title": f.get("title"),
            "action": f.get("suggestion"),
        }
        for i, f in enumerate(ordered[:10], start=1)
    ]

    fix = report.get("fix") or {}
    return {
        "health": health_label(score, has_syntax_error or sections["errors"] > 0),
        "score": score,
        "overview": overview,
        "severity_breakdown": {s: counts.get(s, 0) for s in SEVERITIES},
        "section_breakdown": sections,
        "fix_list": fix_list,
        "fix_available": bool(fix.get("verified")),
    }
