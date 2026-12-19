"""Tests for the PR summary and the conversational assistant. No real LLM calls."""

from app import api_extra
from app.agents import assistant
from app.agents.llm import LLMError
from app.agents.pr_summary import build_summary, health_label

REPORT = {
    "counts": {"critical": 1, "high": 1, "medium": 0, "low": 0},
    "score": 65,
    "syntax_error": None,
    "fix": {"verified": True},
    "findings": [
        {"agent": "security", "category": "SQL Injection", "severity": "critical",
         "title": "SQL built from input", "line": 4, "suggestion": "Use parameters"},
        {"agent": "quality", "category": "Error Handling", "severity": "high",
         "title": "No error handling", "line": 9, "suggestion": "Catch errors"},
    ],
}

PASSAGES = [
    {"source": "SQL Injection Prevention", "section": "Defense", "url": "https://example.org",
     "category": "A03", "text": "Use parameterized queries."},
]


def test_summary_puts_security_before_runtime_risks():
    summary = build_summary(REPORT)
    assert summary["fix_list"][0]["type"] == "Security"
    assert summary["fix_list"][1]["type"] == "Runtime risk"
    assert summary["fix_available"] is True
    assert summary["health"] == "Poor"


def test_summary_is_not_ready_when_code_does_not_parse():
    report = {"counts": {}, "score": None, "syntax_error": {"message": "x"}, "findings": [], "fix": None}
    assert build_summary(report)["health"] == "Not ready"


def test_health_label_bands():
    assert health_label(95, False) == "Good"
    assert health_label(75, False) == "Needs attention"
    assert health_label(10, False) == "Critical"
    assert health_label(None, False) == "Not scored"


def test_assistant_uses_the_llm_answer(monkeypatch):
    monkeypatch.setattr(assistant, "generate_json", lambda prompt: {"answer": "Use parameters."})
    result = assistant.answer_question("How do I fix SQL injection?", REPORT["findings"], PASSAGES)
    assert result["mode"] == "generated"
    assert result["answer"] == "Use parameters."


def test_assistant_falls_back_to_findings_when_llm_fails(monkeypatch):
    def down(prompt):
        raise LLMError("Gemini returned 429")

    monkeypatch.setattr(assistant, "generate_json", down)
    result = assistant.answer_question("How do I fix SQL injection?", REPORT["findings"], PASSAGES)
    assert result["mode"] == "fallback"
    assert "429" in result["note"]
    assert result["answer"].startswith("Main issues:")


def test_assistant_prompt_includes_the_code_and_asks_for_short_answers(monkeypatch):
    seen = {}

    def fake(prompt):
        seen["prompt"] = prompt
        return {"answer": "Line 2 is unsafe."}

    monkeypatch.setattr(assistant, "generate_json", fake)
    assistant.answer_question("Is this safe?", [], [], code="import os\nos.system(x)", language="python")
    assert "os.system(x)" in seen["prompt"]
    assert "**How to fix**" in seen["prompt"] and "```python" in seen["prompt"]


def test_assistant_declines_questions_that_are_not_about_code(monkeypatch):
    seen = {}

    def fake(prompt):
        seen["prompt"] = prompt
        return {"answer": "Paris", "off_topic": True}

    monkeypatch.setattr(assistant, "generate_json", fake)
    result = assistant.answer_question("What is the capital of France?", REPORT["findings"], PASSAGES)
    assert result["mode"] == "off_topic"
    assert result["answer"] == assistant.OFF_TOPIC_ANSWER
    assert "Paris" not in result["answer"]
    assert '"off_topic": true' in seen["prompt"]


def test_assistant_answers_when_the_model_marks_it_in_scope(monkeypatch):
    monkeypatch.setattr(assistant, "generate_json", lambda p: {"answer": "Fix line 22 first.", "off_topic": False})
    result = assistant.answer_question("What should I fix first?", REPORT["findings"], PASSAGES)
    assert result == {"answer": "Fix line 22 first.", "mode": "generated", "note": ""}


class FakeRetriever:
    def search(self, query, k=5, category=None):
        return []


def test_summary_endpoint(client):
    r = client.post("/api/summary", json={"report": REPORT})
    assert r.status_code == 200
    assert r.json()["fix_available"] is True


def test_assistant_endpoint_works_without_knowledge_base(client, monkeypatch):
    monkeypatch.setattr(api_extra, "get_retriever", lambda: FakeRetriever())
    monkeypatch.setattr(assistant, "generate_json", lambda prompt: {"answer": "Looks fine."})
    r = client.post("/api/assistant", json={"question": "Is this safe?", "report": REPORT})
    assert r.status_code == 200
    assert r.json()["answer"] == "Looks fine."
    assert "sources" not in r.json()
