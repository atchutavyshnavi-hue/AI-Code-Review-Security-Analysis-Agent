"""Tests for the Remediation Agent. The LLM is replaced with fake answers."""

from app.agents import orchestrator, quality_agent, remediation_agent, security_agent
from app.agents.remediation_agent import suggest_fix
from app.agents.review import parse_findings

ORIGINAL = 'cur.execute("SELECT * FROM users WHERE name = \'" + name + "\'")\n'
GOOD_FIX = {"corrected_code": 'cur.execute("SELECT * FROM users WHERE name = ?", (name,))\n',
            "changes": ["Use a parameterized query"]}
BAD_FIX = {"corrected_code": "def broken(:\n    pass\n", "changes": ["Broken on purpose"]}
SECURITY_ANSWER = {"findings": [{"category": "SQL Injection", "owasp": "A05:2025 Injection", "line": 1,
                                 "severity": "critical", "title": "SQL built from input",
                                 "explanation": "x", "suggestion": "Use a parameterized query"}]}


def test_valid_fix_is_verified(monkeypatch):
    monkeypatch.setattr(remediation_agent, "generate_json", lambda prompt: GOOD_FIX)
    findings = [f.__dict__ for f in parse_findings(SECURITY_ANSWER, "security")]
    fix = suggest_fix(ORIGINAL, "python", "Python", findings)
    assert fix["verified"] is True
    assert fix["verify_message"] == ""
    assert fix["changes"] == ["Use a parameterized query"]


def test_invalid_fix_is_flagged(monkeypatch):
    monkeypatch.setattr(remediation_agent, "generate_json", lambda prompt: BAD_FIX)
    findings = [f.__dict__ for f in parse_findings(SECURITY_ANSWER, "security")]
    fix = suggest_fix(ORIGINAL, "python", "Python", findings)
    assert fix["verified"] is False
    assert fix["verify_message"] != ""


def test_orchestrator_returns_fix_when_there_are_findings(monkeypatch):
    monkeypatch.setattr(quality_agent, "generate_json", lambda prompt: {"findings": []})
    monkeypatch.setattr(security_agent, "generate_json", lambda prompt: SECURITY_ANSWER)
    monkeypatch.setattr(remediation_agent, "generate_json", lambda prompt: GOOD_FIX)
    report = orchestrator.run_review(ORIGINAL, "python")
    assert report["fix"]["verified"] is True
    assert report["errors"] == {}


def test_no_fix_when_there_are_no_findings(monkeypatch):
    monkeypatch.setattr(quality_agent, "generate_json", lambda prompt: {"findings": []})
    monkeypatch.setattr(security_agent, "generate_json", lambda prompt: {"findings": []})

    def must_not_run(prompt):
        raise AssertionError("remediation should not run without findings")

    monkeypatch.setattr(remediation_agent, "generate_json", must_not_run)
    report = orchestrator.run_review("x = 1\n", "python")
    assert report["fix"] is None
