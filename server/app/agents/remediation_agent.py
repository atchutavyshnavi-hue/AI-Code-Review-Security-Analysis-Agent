"""Remediation Agent: writes corrected code for the findings, then checks that it parses and is safe."""

from __future__ import annotations

import re

from app.agents.llm import generate_json
from app.agents.review import number_lines
from app.submission.validator import validate

PROMPT = """You are a senior {language} engineer. The code below has these review findings:
{findings}

Rewrite the complete code so every finding is fixed. Keep the behaviour the same otherwise.
Rules you must follow:
- Use parameterized queries for SQL, for example cursor.execute("SELECT ... WHERE id = ?", (user_id,)).
- Never use eval, exec or pickle. For literal values use ast.literal_eval. For arithmetic or formulas,
  write a small parser that handles only numbers and the + - * / operators.
- Do not pass user input to shell commands. Use subprocess.run with a list of arguments and never shell=True.
- Read secrets from environment variables (os.environ / System.getenv) and fail clearly if one is missing.
- Hash passwords with bcrypt, argon2 or PBKDF2, never MD5 or SHA-1. Use the secrets module or
  SecureRandom for tokens.
- Never swallow errors: no empty except/catch blocks and no "except: pass". Catch the specific
  exception and log it, re-raise it, or return a clear error.
- Close files and connections with "with" (Python) or try-with-resources (Java).
- Fix the quality findings too (names, long functions, duplicated logic), but keep the public
  function and class names that other code may call.
- Keep every line break and the indentation of the original. The corrected_code value must
  span multiple lines, not one line. Do not include the line numbers in the code.
- Keep the same language.

Return ONLY a JSON object in this shape:
{{"corrected_code": "<the complete corrected code>",
  "changes": ["<one short sentence per change, starting with the line number, e.g. 'Line 12: used a parameterized query'>"]}}

Original code, with line numbers:
{numbered_code}
"""

# Calls the corrected code must never contain, by language. Each entry is (name, regex).
FORBIDDEN_CALLS = {
    "python": [
        ("eval", r"\beval\s*\("),
        ("exec", r"\bexec\s*\("),
        ("pickle", r"\bpickle\.loads?\s*\("),
    ],
}


# Patterns that are allowed but poor practice; reported as warnings, the fix stays verified.
EMPTY_HANDLERS = {
    "python": r"except[^\n:]*:\s*\n\s*pass\b",
    "java": r"catch\s*\([^)]*\)\s*\{\s*\}",
}


def find_empty_handlers(code: str, language: str) -> bool:
    pattern = EMPTY_HANDLERS.get(language)
    return bool(pattern and re.search(pattern, code))


def find_forbidden_calls(code: str, language: str) -> list[str]:
    """Return the names of unsafe calls that appear in the code. ast.literal_eval is allowed."""
    return [name for name, pattern in FORBIDDEN_CALLS.get(language, []) if re.search(pattern, code)]


def suggest_fix(code: str, language: str, language_name: str, findings: list[dict]) -> dict:
    """Return corrected code, the changes made, and whether the corrected code parses and is safe."""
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
    if not check.is_valid:
        return {"corrected_code": corrected, "changes": changes, "verified": False,
                "verify_message": check.error.message}

    forbidden = find_forbidden_calls(corrected, language)
    if forbidden:
        return {"corrected_code": corrected, "changes": changes, "verified": False,
                "verify_message": f"The corrected code still uses unsafe calls: {', '.join(forbidden)}. Run the review again."}

    warnings = []
    if find_empty_handlers(corrected, language):
        warnings.append("The corrected code still has an empty error handler; consider logging or re-raising.")
    return {"corrected_code": corrected, "changes": changes, "verified": True, "verify_message": "",
            "warnings": warnings}
