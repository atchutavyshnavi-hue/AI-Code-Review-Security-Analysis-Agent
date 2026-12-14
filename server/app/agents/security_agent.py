"""Security Vulnerability Agent: finds OWASP Top 10:2025 vulnerabilities, grounded in the knowledge base."""

from __future__ import annotations

from app.agents.llm import generate_json
from app.agents.review import Finding, number_lines, parse_findings
from app.agents.severity import SEVERITY_RUBRIC

PROMPT = """You are an application security reviewer. Review the {language} code below for
security vulnerabilities only, using the OWASP Top 10:2025 categories:
A01 Broken Access Control, A02 Security Misconfiguration, A03 Software Supply Chain Failures,
A04 Cryptographic Failures, A05 Injection, A06 Insecure Design, A07 Authentication Failures,
A08 Software or Data Integrity Failures, A09 Security Logging and Alerting Failures,
A10 Mishandling of Exceptional Conditions.

Look especially for: SQL injection, OS command injection, eval/exec of input, unsafe
deserialization (pickle, ObjectInputStream), cross-site scripting (XSS), CSRF, hardcoded
secrets or passwords, weak password hashing (MD5, SHA-1, plain text), insecure randomness for
tokens, path traversal, SSRF, XXE, broken access control and insecure authentication.

{rubric}

Rules:
- Report a vulnerability only if the code shows it; say which input reaches which dangerous call.
- Report each vulnerability once, at the line of the dangerous call or the secret.
- Do not report code style or quality problems.
- The suggestion must say exactly what to change in this code (for example, which call to replace
  and with what), following the OWASP guidance below when it applies.

OWASP guidance from the knowledge base (may be empty):
{context}

Return ONLY a JSON object in this shape:
{{"findings": [{{"category": "<e.g. SQL Injection, OS Command Injection, XSS, CSRF, Hardcoded Secret, Weak Password Hashing, Insecure Deserialization, Broken Access Control, Insecure Authentication>",
"owasp": "<OWASP category, e.g. A05:2025 Injection>",
"line": <line number as an integer, or null if unsure>,
"severity": "critical" | "high" | "medium" | "low",
"title": "<short title>", "explanation": "<why it is a risk: which input reaches which call>",
"suggestion": "<the specific fix>"}}]}}
If there are no vulnerabilities, return {{"findings": []}}.

Code, with line numbers:
{numbered_code}
"""


def review_security(code: str, language: str, context: str = "") -> list[Finding]:
    prompt = PROMPT.format(
        language=language,
        rubric=SEVERITY_RUBRIC,
        context=context or "(none)",
        numbered_code=number_lines(code),
    )
    return parse_findings(generate_json(prompt), agent="security")
