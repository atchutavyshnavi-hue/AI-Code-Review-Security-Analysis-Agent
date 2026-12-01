"""Tests for the review agents. The LLM is replaced with fake answers, so no API key is needed."""

import pytest

from app.agents import orchestrator, quality_agent, security_agent
from app.agents.llm import LLMError
from app.agents.review import parse_findings

QUALITY_ANSWER = {"findings": [{"category": "Naming", "line": 3, "severity": "Low",
                                "title": "Unclear name", "explanation": "x", "suggestion": "y"}]}
SECURITY_ANSWER = {"findings": [{"category": "SQL Injection", "owasp": "A05:2025 Injection", "line": 5,
                                 "severity": "critical", "title": "SQL built from input",
                                 "explanation": "x", "suggestion": "y"}]}


def test_parse_findings_fixes_bad_values():
    findings = parse_findings({"findings": [{"severity": "extreme", "line": "x", "title": "T"}]}, "quality")
    assert findings[0].severity == "low"   # unknown severity becomes low
    assert findings[0].line is None        # non-integer line becomes None
    assert findings[0].id == "Q-001"


def test_parse_findings_handles_empty_answer():
    assert parse_findings({"findings": []}, "security") == []
    assert parse_findings({}, "security") == []


def test_orchestrator_merges_and_sorts_by_severity(monkeypatch):
    from app.agents import remediation_agent

    monkeypatch.setattr(quality_agent, "generate_json", lambda prompt: QUALITY_ANSWER)
    monkeypatch.setattr(security_agent, "generate_json", lambda prompt: SECURITY_ANSWER)
    monkeypatch.setattr(remediation_agent, "generate_json",
                        lambda prompt: {"corrected_code": "x = 1\n", "changes": []})
    report = orchestrator.run_review("x = 1\n", "python")
    assert [f["agent"] for f in report["findings"]] == ["security", "quality"]  # critical first
    assert report["counts"]["critical"] == 1 and report["counts"]["low"] == 1
    assert "quality" not in report["errors"] and "security" not in report["errors"]


def test_one_failing_agent_keeps_the_other_results(monkeypatch):
    def broken(prompt):
        raise LLMError("Gemini returned 429: quota exceeded")

    monkeypatch.setattr(quality_agent, "generate_json", broken)
    monkeypatch.setattr(security_agent, "generate_json", lambda prompt: SECURITY_ANSWER)
    report = orchestrator.run_review("x = 1\n", "python")
    assert len(report["findings"]) == 1
    assert "quality" in report["errors"] and "429" in report["errors"]["quality"]


def test_review_endpoint_refuses_invalid_code_without_calling_the_model(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    def must_not_run(prompt):
        raise AssertionError("the model should not be called for invalid code")

    monkeypatch.setattr(quality_agent, "generate_json", must_not_run)
    monkeypatch.setattr(security_agent, "generate_json", must_not_run)
    r = client.post("/api/reviews", json={"code": "def f(:\n    pass\n", "language": "python"})
    assert r.status_code == 422
    assert r.json()["syntax_error"]["line"] == 1


def test_review_endpoint_returns_findings(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(quality_agent, "generate_json", lambda prompt: QUALITY_ANSWER)
    monkeypatch.setattr(security_agent, "generate_json", lambda prompt: SECURITY_ANSWER)
    r = client.post("/api/reviews", json={"code": "x = 1\n", "language": "python"})
    assert r.status_code == 200
    assert len(r.json()["findings"]) == 2


def test_review_endpoint_says_when_key_is_missing(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    r = client.post("/api/reviews", json={"code": "x = 1\n", "language": "python"})
    assert r.status_code == 503
    assert "GEMINI_API_KEY" in r.json()["detail"]
