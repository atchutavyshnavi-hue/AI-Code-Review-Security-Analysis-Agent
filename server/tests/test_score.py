"""Tests for the review score and the with_fix switch. The LLM is replaced with fake answers."""

from app.agents import orchestrator, quality_agent, remediation_agent, security_agent
from app.agents.review import Finding


def make(severity, agent="security", category="c"):
    return Finding(id="X", agent=agent, category=category, line=1, severity=severity,
                   title="t", explanation="", suggestion="")


def test_suggestions_do_not_lower_the_score():
    suggestions = [make("low", agent="quality", category="Naming")] * 5
    assert orchestrator.score_findings(suggestions) == 100
    runtime = make("high", agent="quality", category="Error Handling")
    assert orchestrator.score_findings(suggestions + [runtime]) == 90


def test_score_starts_at_100_and_falls_by_severity():
    assert orchestrator.score_findings([]) == 100
    assert orchestrator.score_findings([make("high")]) == 90
    assert orchestrator.score_findings([make("critical"), make("medium")]) == 74


def test_score_tells_bad_code_apart_from_very_bad_code():
    # 3 critical, 3 high, 5 medium: the old formula gave 0
    many = [make("critical")] * 3 + [make("high")] * 3 + [make("medium")] * 5
    assert orchestrator.score_findings(many) == 27
    assert 0 < orchestrator.score_findings([make("critical")] * 10) < orchestrator.score_findings(many)


def test_score_is_reported_when_both_agents_finish(monkeypatch):
    monkeypatch.setattr(quality_agent, "generate_json",
                        lambda p: {"findings": [{"severity": "high", "title": "Crash on empty input", "category": "Error Handling"}]})
    monkeypatch.setattr(security_agent, "generate_json", lambda p: {"findings": []})
    report = orchestrator.run_review("x = 1\n", "python", with_fix=False)
    assert report["score"] == 90


def test_score_is_none_when_an_analysis_agent_fails(monkeypatch):
    from app.agents.llm import LLMError

    def broken(prompt):
        raise LLMError("Gemini returned 503")

    monkeypatch.setattr(quality_agent, "generate_json", broken)
    monkeypatch.setattr(security_agent, "generate_json", lambda p: {"findings": []})
    report = orchestrator.run_review("x = 1\n", "python", with_fix=False)
    assert report["score"] is None


def test_with_fix_false_skips_remediation(monkeypatch):
    monkeypatch.setattr(quality_agent, "generate_json", lambda p: {"findings": [{"severity": "high", "title": "Crash on empty list", "category": "Error Handling"}]})
    monkeypatch.setattr(security_agent, "generate_json", lambda p: {"findings": []})

    def must_not_run(prompt):
        raise AssertionError("remediation should be skipped")

    monkeypatch.setattr(remediation_agent, "generate_json", must_not_run)
    report = orchestrator.run_review("x = 1\n", "python", with_fix=False)
    assert report["fix"] is None and report["score"] == 90
