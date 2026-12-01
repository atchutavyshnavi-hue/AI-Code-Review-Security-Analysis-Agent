"""Syntax validation for submitted Python and Java code.

Python is checked with the built-in `ast` module and Java with `javalang`.
The code is only parsed, never executed.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass

import javalang

SUPPORTED_LANGUAGES = ("python", "java")
EXTENSION_TO_LANGUAGE = {".py": "python", ".java": "java"}

# Java snippets (a single method or a few statements) are not complete
# compilation units, so they are retried inside these wrappers.
_JAVA_CLASS_WRAPPER = "class __Snippet__ {\n%s\n}"
_JAVA_METHOD_WRAPPER = "class __Snippet__ {\nvoid __snippet__() {\n%s\n}\n}"


@dataclass
class SyntaxErrorInfo:
    message: str
    line: int | None = None
    column: int | None = None


@dataclass
class ValidationResult:
    is_valid: bool
    error: SyntaxErrorInfo | None = None
    java_mode: str | None = None  # "file", "class_body" or "statements" for Java


def language_from_filename(filename: str) -> str | None:
    """Return "python" or "java" for a supported extension, else None."""
    lowered = filename.lower()
    for ext, lang in EXTENSION_TO_LANGUAGE.items():
        if lowered.endswith(ext):
            return lang
    return None


def validate(code: str, language: str) -> ValidationResult:
    """Validate the syntax of `code` written in `language`."""
    if language == "python":
        return _validate_python(code)
    if language == "java":
        return _validate_java(code)
    raise ValueError(f"Unsupported language: {language}")


def _validate_python(code: str) -> ValidationResult:
    try:
        ast.parse(code)
    except SyntaxError as exc:
        return ValidationResult(
            is_valid=False,
            error=SyntaxErrorInfo(
                message=f"{type(exc).__name__}: {exc.msg}",
                line=exc.lineno,
                column=exc.offset,
            ),
        )
    except ValueError as exc:  # e.g. source contains null bytes
        return ValidationResult(is_valid=False, error=SyntaxErrorInfo(message=str(exc)))
    return ValidationResult(is_valid=True)


def _validate_java(code: str) -> ValidationResult:
    # 1. A complete file: package/imports/class declarations.
    first_error = _parse_java(code, line_offset=0)
    if first_error is None:
        return ValidationResult(is_valid=True, java_mode="file")

    # 2. Members of a class (methods, fields) without the class around them.
    if _parse_java(_JAVA_CLASS_WRAPPER % code, line_offset=1) is None:
        return ValidationResult(is_valid=True, java_mode="class_body")

    # 3. Plain statements without a method around them.
    if _parse_java(_JAVA_METHOD_WRAPPER % code, line_offset=2) is None:
        return ValidationResult(is_valid=True, java_mode="statements")

    # Report the error from the original, unwrapped code.
    if first_error.line is None:
        first_error.line = max(1, code.count("\n") + 1)
    return ValidationResult(is_valid=False, error=first_error)


def _parse_java(code: str, line_offset: int) -> SyntaxErrorInfo | None:
    """Parse Java code; return None if valid, else the error found."""
    try:
        javalang.parse.parse(code)
        return None
    except javalang.parser.JavaSyntaxError as exc:
        position = getattr(getattr(exc, "at", None), "position", None)
        token = getattr(getattr(exc, "at", None), "value", None)
        description = exc.description or "Invalid syntax"
        message = f"JavaSyntaxError: {description}"
        if token not in (None, "None"):
            message += f" near '{token}'"
        line = position.line - line_offset if position else None
        column = position.column if position else None
        if description.startswith("Expected ';'") and line and line > 1:
            # javalang reports the token *after* the missing semicolon.
            message += "; check the end of the previous line for a missing ';'"
        return SyntaxErrorInfo(message=message, line=line, column=column)
    except javalang.tokenizer.LexerError as exc:
        text = str(exc)
        match = re.search(r"line (\d+)", text)
        line = int(match.group(1)) - line_offset if match else None
        reason = text.split(" at ", 1)[0]
        return SyntaxErrorInfo(message=f"LexerError: {reason}", line=line)
    except Exception as exc:  # javalang can raise other errors on odd input
        return SyntaxErrorInfo(message=f"Could not parse Java code: {type(exc).__name__}")
