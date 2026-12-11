"""Tests that the corrected code cannot keep eval, exec or pickle. No real LLM calls."""

from app.agents import remediation_agent
from app.agents.remediation_agent import find_forbidden_calls

FINDINGS = [{"severity": "high", "title": "eval on input", "suggestion": "use literal_eval", "line": 1}]


def test_literal_eval_is_allowed():
    assert find_forbidden_calls("import ast\nx = ast.literal_eval(s)\n", "python") == []


def test_eval_is_flagged():
    assert find_forbidden_calls("x = eval(s)\n", "python") == ["eval"]


def test_exec_and_pickle_are_flagged():
    code = "exec(s)\nobj = pickle.loads(data)\n"
    assert find_forbidden_calls(code, "python") == ["exec", "pickle"]


def test_fix_that_keeps_eval_is_not_verified(monkeypatch):
    monkeypatch.setattr(remediation_agent, "generate_json",
                        lambda p: {"corrected_code": "x = eval(s)\ny = 2\n", "changes": []})
    fix = remediation_agent.suggest_fix("x = 1\ny = 2\nz = 3\n", "python", "Python", FINDINGS)
    assert fix["verified"] is False
    assert "eval" in fix["verify_message"]


def test_safe_fix_is_verified(monkeypatch):
    monkeypatch.setattr(remediation_agent, "generate_json",
                        lambda p: {"corrected_code": "import ast\nx = ast.literal_eval(s)\ny = 2\n", "changes": []})
    fix = remediation_agent.suggest_fix("x = 1\ny = 2\nz = 3\n", "python", "Python", FINDINGS)
    assert fix["verified"] is True
