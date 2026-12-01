"""Tests for the review score and the with_fix switch. The LLM is replaced with fake answers."""

from app.agents import orchestrator, quality_agent, remediation_agent, security_agent
from app.agents.review import Finding


def make(severity):
    return Finding(id="X", agent="q", category="c", line=1, severity=severity,
                   title="t", explanation="", suggestion="")


def test_score_starts_at_100_and_subtracts_by_severity():
    assert orchestrator.score_findings([]) == 100
    assert orchestrator.score_findings([make("critical"), make("medium")]) == 70
    assert orchestrator.score_findings([make("critical")] * 10) == 0  # never below 0


def test_score_is_reported_when_both_agents_finish(monkeypatch):
    monkeypatch.setattr(quality_agent, "generate_json",
                        lambda p: {"findings": [{"severity": "medium", "title": "t"}]})
    monkeypatch.setattr(security_agent, "generate_json", lambda p: {"findings": []})
    report = orchestrator.run_review("x = 1\n", "python", with_fix=False)
    assert report["score"] == 95


def test_score_is_none_when_an_analysis_agent_fails(monkeypatch):
    from app.agents.llm import LLMError

    def broken(prompt):
        raise LLMError("Gemini returned 503")

    monkeypatch.setattr(quality_agent, "generate_json", broken)
    monkeypatch.setattr(security_agent, "generate_json", lambda p: {"findings": []})
    report = orchestrator.run_review("x = 1\n", "python", with_fix=False)
    assert report["score"] is None


def test_with_fix_false_skips_remediation(monkeypatch):
    monkeypatch.setattr(quality_agent, "generate_json", lambda p: {"findings": [{"severity": "high", "title": "t"}]})
    monkeypatch.setattr(security_agent, "generate_json", lambda p: {"findings": []})

    def must_not_run(prompt):
        raise AssertionError("remediation should be skipped")

    monkeypatch.setattr(remediation_agent, "generate_json", must_not_run)
    report = orchestrator.run_review("x = 1\n", "python", with_fix=False)
    assert report["fix"] is None and report["score"] == 90
