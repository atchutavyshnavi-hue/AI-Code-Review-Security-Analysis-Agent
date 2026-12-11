"""Tests for the compile check (pyflakes for Python, javac for Java) and the syntax-error fix.
No real LLM calls: the agents are replaced with fake answers.
"""

import shutil

import pytest

from app.agents import compile_check, orchestrator, quality_agent, remediation_agent, security_agent
from app.agents.compile_check import check_java, check_python, run_compile_check

needs_javac = pytest.mark.skipif(shutil.which("javac") is None, reason="javac is not installed")


# ---------- Python name check (pyflakes) ----------

def test_python_undefined_name_is_reported_with_line():
    report = check_python("x = 1\nprint(y)\n")
    assert len(report.issues) == 1
    assert report.issues[0].line == 2
    assert "undefined name 'y'" in report.issues[0].message
    assert report.issues[0].category == "Undefined name"


def test_python_warnings_are_not_reported():
    # An unused import is a warning, not an error, so it is left out.
    assert check_python("import os\n\ndef f(a):\n    return a\n").issues == []


def test_run_compile_check_never_raises(monkeypatch):
    def broken(code):
        raise RuntimeError("boom")

    monkeypatch.setattr(compile_check, "check_python", broken)
    report = run_compile_check("x = 1\n", "python")
    assert report.issues == [] and "boom" in report.note


# ---------- Java compile check (javac) ----------

@needs_javac
def test_java_cannot_find_symbol_reports_line_and_symbol():
    code = (
        "public class Demo {\n"
        "    public static void main(String[] args) {\n"
        "        System.out.println(count);\n"
        "    }\n"
        "}\n"
    )
    report = check_java(code)
    assert report.issues
    assert report.issues[0].line == 3
    assert "cannot find symbol" in report.issues[0].message
    assert "symbol: variable count" in report.issues[0].message
    assert report.issues[0].category == "Undefined symbol"


@needs_javac
def test_java_snippet_line_numbers_match_the_user_code():
    # Two statements: the validator treats this as "statements" mode, so javac sees a wrapper.
    code = "int total = 0;\ntotal = total + missing;\n"
    report = check_java(code)
    assert report.issues and report.issues[0].line == 2


def test_missing_javac_is_reported_as_a_note(monkeypatch):
    monkeypatch.setattr(compile_check, "_find_javac", lambda: None)
    report = check_java("class A {}")
    assert report.issues == []
    assert "javac" in report.note


# ---------- Findings and score ----------

def test_undefined_name_becomes_a_compile_finding(monkeypatch):
    monkeypatch.setattr(quality_agent, "generate_json", lambda p: {"findings": []})
    monkeypatch.setattr(security_agent, "generate_json", lambda p: {"findings": []})
    report = orchestrator.run_review("print(total)\n", "python", with_fix=False)
    compile_items = [f for f in report["findings"] if f["agent"] == "compile"]
    assert compile_items and compile_items[0]["line"] == 1
    assert compile_items[0]["id"] == "C-001"
    assert report["score"] == 90  # one high-severity finding = 10 penalty


# ---------- Code that does not parse still gets a corrected version ----------

def test_syntax_error_still_gets_a_corrected_version(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    def must_not_run(prompt):
        raise AssertionError("analysis agents should be skipped for code that does not parse")

    monkeypatch.setattr(quality_agent, "generate_json", must_not_run)
    monkeypatch.setattr(security_agent, "generate_json", must_not_run)
    monkeypatch.setattr(remediation_agent, "generate_json",
                        lambda prompt: {"corrected_code": "print('hi')\n", "changes": ["closed the parenthesis"]})

    r = client.post("/api/reviews", json={"code": "print('hi'\n", "language": "python"})
    assert r.status_code == 200
    body = r.json()
    assert body["findings"][0]["category"] == "Syntax error"
    assert body["findings"][0]["line"] == 1
    assert body["syntax_error"]["line"] == 1
    assert body["score"] is None
    assert body["fix"]["verified"] is True
    assert body["fix"]["corrected_code"] == "print('hi')"  # suggest_fix strips the ends
