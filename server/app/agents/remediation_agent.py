"""Remediation Agent: writes corrected code for the findings, then checks that it parses."""

from __future__ import annotations

from app.agents.llm import generate_json
from app.agents.review import number_lines
from app.submission.validator import validate

PROMPT = """You are a senior {language} engineer. The code below has these review findings:
{findings}

Rewrite the complete code so every finding is fixed. Keep the behaviour the same otherwise.
Use parameterized queries for SQL, do not pass user input to shell commands, and read
secrets from environment variables. Keep the same language.
Keep every line break and the indentation of the original. The corrected_code value must
span multiple lines, not one line. Do not include the line numbers in the code.

Return ONLY a JSON object in this shape:
{{"corrected_code": "<the complete corrected code>", "changes": ["<one short sentence per change>"]}}

Original code, with line numbers:
{numbered_code}
"""


def suggest_fix(code: str, language: str, language_name: str, findings: list[dict]) -> dict:
    """Return corrected code, the changes made, and whether the corrected code parses."""
    summary = "\n".join(
        f"- line {f.get('line') or '?'}: [{f['severity']}] {f['title']}. Fix: {f['suggestion']}"
        for f in findings
    )
    data = generate_json(
        PROMPT.format(language=language_name, findings=summary, numbered_code=number_lines(code))
    )
    corrected = str(data.get("corrected_code", "")).strip()
    raw_changes = data.get("changes", [])
    changes = [str(c) for c in raw_changes] if isinstance(raw_changes, list) else []

    if not corrected:
        return {"corrected_code": "", "changes": changes, "verified": False,
                "verify_message": "The model returned no code."}

    # A long program returned on one line means the model lost the line breaks.
    if code.count("\n") > 2 and corrected.count("\n") == 0:
        return {"corrected_code": corrected, "changes": changes, "verified": False,
                "verify_message": "The model removed the line breaks, so the code cannot be used. Run the review again."}

    check = validate(corrected, language)
    return {
        "corrected_code": corrected,
        "changes": changes,
        "verified": check.is_valid,
        "verify_message": "" if check.is_valid else check.error.message,
    }
