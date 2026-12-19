"""Milestone 4: the end-to-end evaluation harness (labels, matching, a full offline run)."""

import json

import pytest

from app.submission.validator import validate
from evaluation import metrics, run

SPECS = {k: v for k, v in json.loads(run.LABELS.read_text(encoding="utf-8")).items() if not k.startswith("_")}


def test_every_sample_exists_parses_and_every_label_resolves():
    assert len(SPECS) >= 7
    assert {s["complexity"] for s in SPECS.values()} >= {"simple", "medium", "complex", "clean"}
    assert {s["language"] for s in SPECS.values()} == {"python", "java"}
    for name, spec in SPECS.items():
        code = (run.SAMPLES / name).read_text(encoding="utf-8")
        assert validate(code, spec["language"]).is_valid, name
        labels = metrics.resolve_labels(code, spec["expected"])
        assert all(lb["line"] for lb in labels)


LABELS = [
    {"agent": "security", "type": "SQLi", "line": 10, "severity": "critical", "owasp": "A05", "keywords": ["sql"]},
    {"agent": "quality", "type": "Naming", "line": 3, "severity": "low", "keywords": ["name"]},
]


def f(agent, line, title, severity="high", owasp=None):
    return {"agent": agent, "line": line, "title": title, "category": "", "explanation": "", "suggestion": "",
            "severity": severity, "owasp": owasp}


def test_matching_needs_agent_line_and_keyword():
    findings = [
        f("security", 11, "SQL injection", "critical", "A05:2025 Injection"),
        f("security", 40, "SQL injection elsewhere"),       # too far from the label
        f("quality", 3, "Hardcoded value"),                  # wrong keyword
    ]
    s = metrics.detection_scores(findings, LABELS)
    assert s["security"] == {"tp": 1, "fp": 1, "fn": 0, "precision": 0.5, "recall": 1.0, "f1": pytest.approx(2 / 3)}
    assert s["quality"]["recall"] == 0.0
    assert s["severity"] == {"matched": 1, "exact": 1, "within_one": 1}
    assert s["owasp"]["correct"] == 1
    assert s["missed"] == ["Naming"]


def test_one_finding_matches_only_one_label():
    labels = [dict(LABELS[0]), dict(LABELS[0], type="SQLi 2")]
    s = metrics.detection_scores([f("security", 10, "SQL injection", "critical")], labels)
    assert s["security"]["tp"] == 1 and s["security"]["fn"] == 1


def test_still_detected_and_answer_scores():
    assert metrics.still_detected([f("security", 2, "SQL injection")], LABELS) == ["SQLi"]
    assert metrics.still_detected([], LABELS) == []
    a = metrics.answer_scores("Use a parameterized query with ? placeholders.", ["placeholder"])
    assert a["mentions_expected"] and a["concise"]
    assert metrics.retrieval_hit(["cs-sql_injection_prevention-003"], ["cs-sql_injection_prevention"])


def fake_llm(prompt):
    """Answers like a model would, based on which agent is asking."""
    if "secure-coding mentor" in prompt:
        return {"answer": "Replace eval with ast.literal_eval or a small parser.", "off_topic": False}
    if "code quality" in prompt:
        return {"findings": [{"category": "Error Handling", "line": 15, "severity": "medium",
                              "title": "Bare except swallows errors", "explanation": "", "suggestion": "Catch ValueError."}]}
    if "security vulnerabilities only" in prompt:
        return {"findings": [{"category": "Code Injection", "owasp": "A05", "line": 5, "severity": "high",
                              "title": "eval of user input", "explanation": "", "suggestion": "Use a parser."}]}
    if "Rewrite the complete code" in prompt:
        return {"corrected_code": "import ast\n\n\ndef calculate(expression):\n    return ast.literal_eval(expression)\n",
                "changes": ["Line 5: replaced eval with ast.literal_eval"]}
    return {"answer": "Replace eval with ast.literal_eval or a small parser."}


def test_full_offline_run_of_one_sample(monkeypatch, tmp_path):
    for module in ("quality_agent", "security_agent", "remediation_agent", "assistant"):
        monkeypatch.setattr(f"app.agents.{module}.generate_json", fake_llm)
    monkeypatch.setattr(run, "security_context", lambda code: "", raising=False)
    name = "py_simple_calculator.py"
    result = run.evaluate_sample(name, SPECS[name], retriever=None, delay=0, recheck=True, reports_dir=tmp_path)

    assert result["detection"]["security"]["recall"] == 1.0
    assert result["detection"]["quality"]["recall"] == 1.0
    # calibration raised the eval finding from high to critical, matching the label
    assert result["detection"]["severity"]["exact"] == 1
    assert result["remediation"]["verified"] is True
    assert result["report"]["completeness"] == 1.0
    assert result["assistant"][0]["mentions_expected"] is True
    assert (tmp_path / "py_simple_calculator.pdf").exists()

    agg = run.aggregate([result])
    md = run.markdown([result], agg, {}, run.datetime.now())
    assert "Security Agent precision / recall / F1" in md
