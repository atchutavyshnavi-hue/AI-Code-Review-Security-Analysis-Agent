"""Guess the language of pasted code (Python or Java) when no file name is given.

Two signals are combined:
1. Parsers: if only one language parses the code cleanly, that is strong evidence.
2. Keywords: counts of markers that are typical for each language.

The result always carries a confidence level so the user can check it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.submission.validator import SUPPORTED_LANGUAGES, validate

PYTHON_PATTERNS = [
    r"^\s*def \w+\(.*\)\s*:",                        # def name(...):
    r"^\s*(import \w+|from \w+ import )",             # import os / from x import y
    r"^\s*(if|elif|else|for|while|with|try|except)\b.*:\s*$",  # block headers ending with ':'
    r"^\s*class \w+(\(.*\))?\s*:\s*$",               # class Name:
    r"\bself\.\w+",                                  # self.attribute
    r"\bprint\(",                                    # print(...)
]

JAVA_PATTERNS = [
    r"\bpublic\s+(static\s+)?(final\s+)?(class|void|int|String|boolean)\b",
    r"\bSystem\.out\.",                              # System.out.println
    r"^\s*import java\.",                            # import java.util.List;
    r"\bvoid\s+\w+\s*\(",                            # void method(
    r"\bnew\s+\w+\s*\(",                             # new Object(
    r"\bString\s+\w+\s*=",                           # String x =
    r"\bint\s+\w+\s*=",                              # int x =
    r"\}\s*$",                                       # closing brace at end of a line
]

JAVA_LINE_END_SEMICOLON = re.compile(r";\s*$", re.MULTILINE)


@dataclass
class DetectionResult:
    language: str | None
    confidence: str                      # "high", "medium", "low" or "none"
    scores: dict = field(default_factory=dict)
    note: str = ""


def _keyword_scores(code: str) -> dict[str, int]:
    python = sum(len(re.findall(p, code, re.MULTILINE)) for p in PYTHON_PATTERNS)
    java = sum(len(re.findall(p, code, re.MULTILINE)) for p in JAVA_PATTERNS)
    java += len(JAVA_LINE_END_SEMICOLON.findall(code))
    return {"python": python, "java": java}


def detect_language(code: str) -> DetectionResult:
    """Return the most likely language, with a confidence level and a short note."""
    if not code.strip():
        return DetectionResult(None, "none", note="The code is empty.")

    valid = [lang for lang in SUPPORTED_LANGUAGES if validate(code, lang).is_valid]
    scores = _keyword_scores(code)
    python, java = scores["python"], scores["java"]

    # Case 1: exactly one language parses the code.
    if len(valid) == 1:
        lang = valid[0]
        other = "java" if lang == "python" else "python"
        if scores[lang] >= scores[other]:
            return DetectionResult(lang, "high", scores, "Only this language parses the code.")
        return DetectionResult(lang, "low", scores,
                               "This language parses the code, but the keywords point elsewhere. Please check.")

    # Case 2: both or neither parse. Keywords decide, if they are clear enough.
    if python == 0 and java == 0:
        return DetectionResult(None, "none", scores, "No clear markers found. Please choose the language.")
    if python == java:
        return DetectionResult(None, "low", scores, "Both languages look equally likely. Please choose.")

    lang = "python" if python > java else "java"
    margin = abs(python - java)
    if margin >= 3:
        confidence, note = "medium", "Keywords point to this language. The code has syntax errors."
    else:
        confidence, note = "low", "Keywords are weak. Please check the language."
    return DetectionResult(lang, confidence, scores, note)
