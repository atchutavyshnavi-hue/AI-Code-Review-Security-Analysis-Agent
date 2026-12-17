"""Code Analysis Agent: finds code smells, design problems, complexity and poor practices (not security)."""

from __future__ import annotations

from app.agents.llm import generate_json
from app.agents.review import Finding, number_lines, parse_findings
from app.agents.severity import SEVERITY_RUBRIC

PROMPT = """You are a senior {language} code reviewer. Review the code below for code quality
problems only. Do NOT report security vulnerabilities; a separate agent does that.

Check for:
- Code smells: long functions (over about 40 lines), long parameter lists, magic numbers,
  dead or commented-out code, duplicated logic, global mutable state.
- Design: functions or classes doing several unrelated jobs, tight coupling, mutable default
  arguments (Python), missing abstractions, God classes.
- Complexity: deep nesting (more than 3 levels), complex conditions, high cyclomatic complexity.
- Error handling: bare or overly broad except/catch, swallowed exceptions (pass or empty catch),
  resources not closed (files, connections, streams), missing checks for None/null that WILL
  fail in normal use. Do not report "what if" cases that only fail in unusual situations
  (a missing program or file, the network being down, odd user input at runtime): report error
  handling only when the code will crash or give wrong results when used as intended.
  A bare "raise" inside an except block already keeps the original error and traceback;
  do not report it.
- Naming: unclear or misleading names, inconsistent style ({style}).

{rubric}

Rules:
- Report each problem once, at the line where it starts. Use the line numbers shown.
- Only report problems you can point to in this code. Do not invent issues to fill the list.
- At most 10 findings, the most important first.
- The suggestion must be specific to this code (name the function or variable), not generic advice.

Return ONLY a JSON object in this shape:
{{"findings": [{{"category": "<Code Smell, Design, Complexity, Error Handling or Naming>",
"line": <line number as an integer, or null if unsure>,
"severity": "critical" | "high" | "medium" | "low",
"title": "<short title>", "explanation": "<why it matters, one or two sentences>",
"suggestion": "<the specific change to make>"}}]}}
If there are no problems, return {{"findings": []}}.

Code, with line numbers:
{numbered_code}
"""

STYLE = {"Python": "PEP 8: snake_case functions and variables, PascalCase classes",
         "Java": "Java conventions: camelCase methods and variables, PascalCase classes"}


def review_quality(code: str, language: str) -> list[Finding]:
    prompt = PROMPT.format(
        language=language,
        style=STYLE.get(language, "the language's usual conventions"),
        rubric=SEVERITY_RUBRIC,
        numbered_code=number_lines(code),
    )
    return parse_findings(generate_json(prompt), agent="quality")
