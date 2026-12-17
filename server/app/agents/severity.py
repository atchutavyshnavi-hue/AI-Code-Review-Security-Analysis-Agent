"""Severity consistency (Milestone 4).

The LLM does not always give the same severity to the same kind of problem. This module:

1. gives both analysis agents the same written severity rubric (SEVERITY_RUBRIC), and
2. after the agents answer, applies fixed rules so that a known vulnerability type always
   gets the same severity and OWASP Top 10:2025 category (calibrate_findings), and
3. removes quality findings that repeat a security finding on the same line (deduplicate).
"""

from __future__ import annotations

import re
from dataclasses import replace

from app.agents.review import SEVERITIES, Finding

SEVERITY_RUBRIC = """Severity rubric (use it exactly):
- critical: an attacker can run code or commands, read or change the database, or take over
  accounts (for example SQL injection, OS command injection, eval of user input, unsafe deserialization).
- high: a serious vulnerability or a bug that will give wrong results or crash in normal use
  (for example hardcoded secrets, XSS, broken access control, weak password hashing, path traversal,
  mutable default arguments, resource leaks).
- medium: a weakness that needs extra conditions to be exploited, or a maintainability problem
  that makes bugs likely (for example CSRF, insecure randomness, swallowed exceptions, long or deeply
  nested functions, duplicated logic).
- low: style, naming or a minor improvement with no direct risk."""

OWASP_NAMES = {
    "A01": "A01:2025 Broken Access Control",
    "A02": "A02:2025 Security Misconfiguration",
    "A03": "A03:2025 Software Supply Chain Failures",
    "A04": "A04:2025 Cryptographic Failures",
    "A05": "A05:2025 Injection",
    "A06": "A06:2025 Insecure Design",
    "A07": "A07:2025 Authentication Failures",
    "A08": "A08:2025 Software or Data Integrity Failures",
    "A09": "A09:2025 Security Logging and Alerting Failures",
    "A10": "A10:2025 Mishandling of Exceptional Conditions",
}

# (pattern matched against category + title, severity, OWASP id). The first match wins,
# so more specific patterns come first.
SECURITY_RULES: list[tuple[str, str, str, str]] = [
    (r"sql injection|sqli|sql query built|unparameteri[sz]ed", "critical", "A05", "CWE-89"),
    (r"command injection|os command|shell=true|os\.system|runtime\.exec|processbuilder", "critical", "A05", "CWE-78"),
    (r"code injection|\beval\b|\bexec\b|arbitrary code", "critical", "A05", "CWE-95"),
    (r"deserializ|pickle|objectinputstream|yaml\.load", "critical", "A08", "CWE-502"),
    (r"xxe|xml external entit", "high", "A05", "CWE-611"),
    (r"cross.site scripting|\bxss\b", "high", "A05", "CWE-79"),
    (r"path traversal|directory traversal", "high", "A01", "CWE-22"),
    (r"ssrf|server.side request forgery", "high", "A01", "CWE-918"),
    (r"hard.?coded|embedded (secret|password|key|credential)|secret in (source|code)", "high", "A04", "CWE-798"),
    (r"broken access control|missing authori[sz]ation|idor|insecure direct object|privilege", "high", "A01", "CWE-862"),
    (r"plain.?text password|weak (password )?hash|md5|sha-?1|password storage", "high", "A04", "CWE-916"),
    (r"insecure authentication|broken authentication|weak authentication|authentication bypass", "high", "A07", "CWE-287"),
    (r"csrf|cross.site request forgery", "medium", "A01", "CWE-352"),
    (r"insecure random|predictable (token|random)|java\.util\.random|random\.random", "medium", "A04", "CWE-330"),
    (r"weak (cipher|encryption|crypto)|\becb\b|\bdes\b", "medium", "A04", "CWE-327"),
    (r"debug mode|stack trace|information (disclosure|exposure)|verbose error", "medium", "A02", "CWE-209"),
    (r"sensitive data in log|logging (of )?(password|secret)|log injection", "medium", "A09", "CWE-532"),
    (r"input validation|unvalidated input", "medium", "A05", "CWE-20"),
    (r"cookie|session fixation|session", "medium", "A07", "CWE-384"),
]

# Quality findings: the most severe level each category can have.
QUALITY_MAX = {
    "naming": "low",
    "code smell": "medium",
    "complexity": "medium",
    "design": "medium",
    "error handling": "high",
}


def _rank(severity: str) -> int:
    return SEVERITIES.index(severity)


def _text(f: Finding) -> str:
    return f"{f.category} {f.title}".lower()


def security_rule(f: Finding) -> tuple[str, str, str] | None:
    """The (severity, OWASP id, CWE id) for a finding that matches a known vulnerability type."""
    text = _text(f)
    for pattern, severity, owasp, cwe in SECURITY_RULES:
        if re.search(pattern, text):
            return severity, owasp, cwe
    return None


def normalise_owasp(value: str | None) -> str | None:
    """'A5', 'A05', 'A05:2021 Injection' -> 'A05:2025 Injection'."""
    if not value:
        return None
    m = re.search(r"A0?(\d{1,2})", value.upper())
    if not m:
        return value
    key = f"A{int(m.group(1)):02d}"
    return OWASP_NAMES.get(key, value)


def calibrate(f: Finding) -> Finding:
    if f.agent == "security":
        rule = security_rule(f)
        if rule:
            severity, owasp_id, cwe = rule
            return replace(f, severity=severity, owasp=OWASP_NAMES[owasp_id], cwe=cwe)
        return replace(f, owasp=normalise_owasp(f.owasp))
    if f.agent == "quality":
        cap = QUALITY_MAX.get(f.category.lower(), "high")
        if _rank(f.severity) < _rank(cap):  # more severe than the cap allows
            return replace(f, severity=cap)
    return f


def deduplicate(findings: list[Finding]) -> list[Finding]:
    """Drop quality findings that describe the same problem as a security finding on the same line,
    and exact repeats from one agent."""
    security_lines = {f.line for f in findings if f.agent == "security" and f.line}
    seen: set[tuple] = set()
    kept: list[Finding] = []
    for f in findings:
        key = (f.agent, f.line, f.title.lower().strip())
        if key in seen:
            continue
        if f.agent == "quality" and f.line in security_lines and security_rule(f):
            continue
        seen.add(key)
        kept.append(f)
    return kept


# Error-handling findings that are poor practice rather than a crash risk.
POOR_PRACTICE = (
    r"swallow|bare except|empty (catch|except)|except.*pass|broad|generic exception|catch(es|ing)? exception"
    r"|printstacktrace|ignored|silent|not closed|never closed|leak|close|context manager|try-with-resources"
)


def filter_runtime_risks(findings: list[Finding]) -> list[Finding]:
    """Keep only runtime risks that make the code crash or give wrong results in normal use.

    Error-handling findings rated medium or low are not shown as runtime risks:
    poor practices (swallowed exceptions, broad catches, resources not closed) become suggestions
    (category Code Smell), and "what if" cases (a missing program, unusual input) are dropped.
    """
    kept: list[Finding] = []
    for f in findings:
        if f.agent != "quality" or f.category.lower() != "error handling" or f.severity in ("critical", "high"):
            kept.append(f)
        elif re.search(POOR_PRACTICE, f"{f.title} {f.explanation}".lower()):
            kept.append(replace(f, category="Code Smell"))
    return kept


def calibrate_findings(findings: list[Finding]) -> list[Finding]:
    return deduplicate(filter_runtime_risks([calibrate(f) for f in findings]))
