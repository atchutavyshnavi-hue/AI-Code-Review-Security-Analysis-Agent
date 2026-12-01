"""Security Vulnerability Agent: finds OWASP-style security problems."""

from __future__ import annotations

from app.agents.llm import generate_json
from app.agents.review import Finding, number_lines, parse_findings

PROMPT = """You are an application security reviewer. Review the {language} code below for
security vulnerabilities only, using the OWASP Top 10:2025 categories. Look especially for:
SQL injection, cross-site scripting (XSS), cross-site request forgery (CSRF), hardcoded
secrets or passwords, insecure authentication, and broken access control.

Return ONLY a JSON object in this shape:
{{"findings": [{{"category": "<e.g. SQL Injection, XSS, CSRF, Hardcoded Secret, Insecure Authentication, Broken Access Control>",
"owasp": "<OWASP category, e.g. A05:2025 Injection>",
"line": <line number as an integer, or null if unsure>,
"severity": "critical" | "high" | "medium" | "low",
"title": "<short title>", "explanation": "<why it is a risk>",
"suggestion": "<how to fix it>"}}]}}
If there are no vulnerabilities, return {{"findings": []}}.

Code, with line numbers:
{numbered_code}
"""


def review_security(code: str, language: str) -> list[Finding]:
    data = generate_json(PROMPT.format(language=language, numbered_code=number_lines(code)))
    return parse_findings(data, agent="security")
