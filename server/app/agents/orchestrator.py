"""Runs the Code Analysis, Security and Compile checks in parallel and merges their findings.

Code that does not parse still gets a corrected version: run_syntax_review() reports the
syntax error as a finding and asks the remediation agent for a fixed copy.
"""

from __future__ import annotations

import math

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from app.agents.compile_check import CompileIssue, run_compile_check
from app.agents.llm import LLMError
from app.agents.quality_agent import review_quality
from app.agents.fix_mapping import attach_fix_snippets
from app.agents.remediation_agent import suggest_fix
from app.agents.review import LANGUAGE_NAMES, SEVERITIES, SEVERITY_ORDER, Finding
from app.agents.security_agent import review_security
from app.agents.severity import calibrate_findings
from app.rag.context import security_context
from app.submission.validator import SyntaxErrorInfo


SEVERITY_PENALTY = {"critical": 25, "high": 10, "medium": 5, "low": 2}

COMPILE_EXPLANATION = (
    "Found by the compiler or name checker without running the code. "
    "The program will fail until this is fixed."
)

SYNTAX_EXPLANATION = (
    "The parser could not read this code, so it cannot run. The quality, security and "
    "compile checks were skipped until the syntax is fixed. The corrected code fixes it."
)


def score_findings(findings: list[Finding]) -> int:
    """A rule-based score from 0 to 100, from the findings' severity penalties.

    score = 100 x e^(-penalty / 100), where penalty is 25 per critical, 10 per high, 5 per medium
    and 2 per low finding. Suggestions (style, naming and design) are not counted, so code that
    has only suggestions scores 100. One finding costs about the same as before (one high: 90), but the
    score falls more slowly as findings pile up, so very bad code is still told apart from bad
    code instead of every such file scoring 0.

    This estimates how much the AI found. It is not a guarantee that the code is correct.
    """
    penalty = sum(SEVERITY_PENALTY[f.severity] for f in findings if not is_suggestion(f))
    return round(100 * math.exp(-penalty / 100))


def is_suggestion(f: Finding) -> bool:
    """Style, naming and design findings: shown, but not counted in the score."""
    return f.agent == "quality" and f.category.lower() != "error handling"


def _counts(findings: list[Finding]) -> dict[str, int]:
    return {severity: sum(1 for f in findings if f.severity == severity) for severity in SEVERITIES}


def compile_findings(issues: list[CompileIssue]) -> list[Finding]:
    """Turn compile-check issues into findings, so they show in the same list as the AI findings."""
    findings: list[Finding] = []
    for i, issue in enumerate(issues, start=1):
        if issue.category in ("Undefined name", "Undefined symbol"):
            suggestion = "Declare the variable or function before this line, or correct its spelling."
        else:
            suggestion = "Correct the code at this line so the compiler accepts it."
        findings.append(
            Finding(
                id=f"C-{i:03d}",
                agent="compile",
                category=issue.category,
                line=issue.line,
                severity=issue.severity,
                title=issue.message[:200],
                explanation=COMPILE_EXPLANATION,
                suggestion=suggestion,
            )
        )
    return findings


def syntax_findings(error: SyntaxErrorInfo) -> list[Finding]:
    """The syntax error as a finding, so the portal shows its line, type and message."""
    return [
        Finding(
            id="E-001",
            agent="syntax",
            category="Syntax error",
            line=error.line,
            severity="critical",
            title=error.message[:200],
            explanation=SYNTAX_EXPLANATION,
            suggestion="Fix the syntax at the line shown. The message names the token the parser stopped at.",
        )
    ]


def run_syntax_review(code: str, language: str, error: SyntaxErrorInfo, with_fix: bool = True) -> dict:
    """Review for code that does not parse: report the syntax error and produce a corrected version.

    The quality and security agents are skipped, because they need code that parses.
    The score is None, because the code cannot be scored until it parses.
    """
    name = LANGUAGE_NAMES[language]
    findings = syntax_findings(error)
    finding_dicts = [asdict(f) for f in findings]

    fix = None
    errors: dict[str, str] = {}
    if with_fix:
        try:
            fix = suggest_fix(code, language, name, finding_dicts)
        except LLMError as exc:
            errors["remediation"] = str(exc)
    attach_fix_snippets(finding_dicts, code, fix)

    return {
        "language": language,
        "findings": finding_dicts,
        "counts": _counts(findings),
        "score": None,
        "fix": fix,
        "errors": errors,
        "syntax_error": asdict(error),
    }


def run_review(code: str, language: str, with_fix: bool = True) -> dict:
    """Return all findings, sorted by severity, plus counts and any agent errors.

    If one agent fails (for example, the API key is missing), the other agents'
    findings are still returned, and the failure is listed under "errors".
    The compile check does not use the LLM, so it still works when the API is down.
    """
    name = LANGUAGE_NAMES[language]
    findings: list[Finding] = []
    errors: dict[str, str] = {}

    context = security_context(code)  # OWASP guidance for the Security agent; empty if unavailable

    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {
            "quality": pool.submit(review_quality, code, name),
            "security": pool.submit(review_security, code, name, context),
            "compile": pool.submit(run_compile_check, code, language),
        }
        for agent, job in jobs.items():
            try:
                result = job.result()
            except LLMError as exc:
                errors[agent] = str(exc)
                continue
            if agent == "compile":
                findings.extend(compile_findings(result.issues))
                if result.note:
                    errors["compile"] = result.note
            else:
                findings.extend(result)

    # Same vulnerability type -> same severity and OWASP category; drop duplicate findings.
    findings = calibrate_findings(findings)
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.line or 0))
    finding_dicts = [asdict(f) for f in findings]

    fix = None
    if findings and with_fix:
        try:
            fix = suggest_fix(code, language, name, finding_dicts)
        except LLMError as exc:
            errors["remediation"] = str(exc)
    attach_fix_snippets(finding_dicts, code, fix)

    # The score is only meaningful if both analysis agents finished.
    analysis_failed = "quality" in errors or "security" in errors
    return {
        "language": language,
        "findings": finding_dicts,
        "counts": _counts(findings),
        "score": None if analysis_failed else score_findings(findings),
        "fix": fix,
        "errors": errors,
    }
