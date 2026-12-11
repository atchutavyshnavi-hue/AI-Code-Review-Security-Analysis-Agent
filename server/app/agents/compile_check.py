"""Compile-style checks that the parser alone does not catch.

Python: pyflakes finds undefined names and similar errors. The code is never run.
Java:   javac compiles the code into a temporary folder and reports errors such as
        "cannot find symbol". The compiled classes are deleted; the code is never run.

Both checks report the line number and the error text, so the portal can show
where each error is and what it is.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from app.submission.validator import validate

# pyflakes messages that are real errors. Warnings such as unused imports are skipped
# so the report only shows problems that would stop the code from running.
PYFLAKES_ERRORS = {
    "UndefinedName", "UndefinedExport", "UndefinedLocal", "DuplicateArgument",
    "ReturnOutsideFunction", "YieldOutsideFunction", "ContinueOutsideLoop",
    "BreakOutsideLoop", "TwoStarredExpressions", "FutureFeatureNotDefined",
}

# Java snippets are wrapped the same way the validator wraps them. Each wrapper adds
# lines above the code, so javac line numbers are shifted back by this offset.
JAVA_WRAPPERS = {
    "file": "%s",
    "class_body": "class __Snippet__ {\n%s\n}",
    "statements": "class __Snippet__ {\nvoid __snippet__() {\n%s\n}\n}",
}
JAVA_WRAPPER_OFFSET = {"file": 0, "class_body": 1, "statements": 2}
JAVA_TIMEOUT_SECONDS = 30

JAVAC_ERROR = re.compile(r"^(.+?):(\d+): error: (.*)$")
JAVAC_DETAIL = re.compile(r"^\s+(symbol|location|required|found|reason):\s*(.*)$")
PUBLIC_CLASS = re.compile(r"\bpublic\s+(?:(?:final|abstract)\s+)*(?:class|interface|enum|record)\s+(\w+)")


@dataclass
class CompileIssue:
    line: int | None
    message: str
    severity: str   # always "high" here: these errors stop the code from running
    category: str   # "Undefined name", "Undefined symbol", "Syntax error" or "Compile error"


@dataclass
class CompileReport:
    issues: list[CompileIssue] = field(default_factory=list)
    note: str | None = None  # set when a checker could not run, for example javac is missing


class _Collector:
    """Receives pyflakes messages and keeps the ones that are real errors."""

    def __init__(self) -> None:
        self.items: list[tuple[int | None, str, str]] = []  # (line, pyflakes class name, text)

    def flake(self, message) -> None:
        text = message.message % message.message_args
        self.items.append((message.lineno, type(message).__name__, text))

    def unexpectedError(self, filename, msg) -> None:
        self.items.append((None, "Error", str(msg)))

    def syntaxError(self, filename, msg, lineno, offset, text) -> None:
        self.items.append((lineno, "SyntaxError", msg))


def check_python(code: str) -> CompileReport:
    """Find undefined names and other Python errors with pyflakes."""
    try:
        from pyflakes import api
    except ImportError:
        return CompileReport(note="pyflakes is not installed, so the name check was skipped")

    collector = _Collector()
    api.check(code, "submission.py", reporter=collector)

    issues = []
    for line, kind, text in collector.items:
        if kind == "SyntaxError":
            issues.append(CompileIssue(line=line, message=text, severity="high", category="Syntax error"))
        elif kind in PYFLAKES_ERRORS:
            category = "Undefined name" if kind == "UndefinedName" else "Compile error"
            issues.append(CompileIssue(line=line, message=text, severity="high", category=category))
        elif kind == "Error":
            return CompileReport(note=f"Python name check could not finish: {text}")
    return CompileReport(issues=issues)


def check_java(code: str) -> CompileReport:
    """Compile the Java code with javac into a temporary folder and report its errors."""
    javac = _find_javac()
    if javac is None:
        return CompileReport(note="javac (the Java compiler) was not found, so the Java compile check was skipped. Install a JDK and set JAVA_HOME.")

    mode = validate(code, "java").java_mode or "file"
    source = JAVA_WRAPPERS[mode] % code
    class_name = _public_class_name(code) if mode == "file" else "__Snippet__"

    with tempfile.TemporaryDirectory() as folder:
        source_file = Path(folder) / f"{class_name}.java"
        source_file.write_text(source, encoding="utf-8")
        try:
            result = subprocess.run(
                [javac, "-d", folder, str(source_file)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=JAVA_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return CompileReport(note="javac took too long, so the Java compile check was stopped")

    return CompileReport(issues=_parse_javac(result.stderr, JAVA_WRAPPER_OFFSET[mode]))


def run_compile_check(code: str, language: str) -> CompileReport:
    """Run the checker for the language. Never raises: a failure becomes a note."""
    try:
        if language == "python":
            return check_python(code)
        if language == "java":
            return check_java(code)
    except Exception as exc:  # the review must still run if a checker breaks
        return CompileReport(note=f"Compile check could not run: {exc}")
    return CompileReport()


def _find_javac() -> str | None:
    found = shutil.which("javac")
    if found:
        return found
    java_home = os.getenv("JAVA_HOME")
    if java_home:
        for name in ("javac", "javac.exe"):
            candidate = Path(java_home) / "bin" / name
            if candidate.exists():
                return str(candidate)
    return None


def _public_class_name(code: str) -> str:
    match = PUBLIC_CLASS.search(code)
    return match.group(1) if match else "Main"


def _parse_javac(output: str, offset: int) -> list[CompileIssue]:
    """Turn javac's error output into issues. Each error has a header line and detail lines."""
    raw_errors: list[dict] = []
    for raw in output.splitlines():
        header = JAVAC_ERROR.match(raw)
        if header:
            raw_errors.append({
                "line": int(header.group(2)) - offset,
                "message": header.group(3).strip(),
                "details": [],
            })
            continue
        if JAVAC_DETAIL.match(raw) and raw_errors:
            raw_errors[-1]["details"].append(" ".join(raw.split()))  # collapse javac's padding

    issues = []
    for item in raw_errors:
        message = item["message"]
        if item["details"]:
            message += " (" + "; ".join(item["details"]) + ")"
        category = "Undefined symbol" if message.startswith("cannot find symbol") else "Compile error"
        issues.append(CompileIssue(
            line=max(1, item["line"]),
            message=message,
            severity="high",
            category=category,
        ))
    return issues
