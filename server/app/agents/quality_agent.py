"""Code Analysis Agent: finds code smells, complexity and poor practices (not security)."""

from __future__ import annotations

from app.agents.llm import generate_json
from app.agents.review import Finding, number_lines, parse_findings

PROMPT = """You are a senior code reviewer. Review the {language} code below for code quality
problems only: code smells, functions that are too long, deep nesting, duplicated logic,
unclear names, and missing error handling. Do NOT report security issues.

Return ONLY a JSON object in this shape:
{{"findings": [{{"category": "<Code Smell, Complexity, Design, Error Handling or Naming>",
"line": <line number as an integer, or null if unsure>,
"severity": "critical" | "high" | "medium" | "low",
"title": "<short title>", "explanation": "<why it matters>",
"suggestion": "<how to fix it>"}}]}}
If there are no problems, return {{"findings": []}}.

Code, with line numbers:
{numbered_code}
"""


def review_quality(code: str, language: str) -> list[Finding]:
    data = generate_json(PROMPT.format(language=language, numbered_code=number_lines(code)))
    return parse_findings(data, agent="quality")
