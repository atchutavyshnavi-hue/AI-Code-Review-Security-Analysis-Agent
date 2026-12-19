"""Data endpoints for the dashboard charts."""

import json
from pathlib import Path

from app import api_extra

REPORT = {
    "language": "python", "score": 55, "errors": {},
    "findings": [
        {"id": "S-1", "agent": "security", "category": "SQL Injection", "owasp": "A05:2025 Injection", "line": 3,
         "severity": "critical", "title": "SQL injection", "explanation": "", "suggestion": "Use parameters."},
        {"id": "S-2", "agent": "security", "category": "OS Command Injection", "owasp": "A05:2025 Injection", "line": 9,
         "severity": "critical", "title": "Shell command", "explanation": "", "suggestion": "Use a list."},
        {"id": "S-3", "agent": "security", "category": "Hardcoded Secret", "owasp": "A04:2025 Cryptographic Failures",
         "line": 1, "severity": "high", "title": "Secret in code", "explanation": "", "suggestion": "Use env."},
        {"id": "Q-1", "agent": "quality", "category": "Naming", "line": 5, "severity": "low",
         "title": "Unclear name", "explanation": "", "suggestion": "Rename."},
    ],
}


def test_summary_has_owasp_and_phase_counts(client):
    data = client.post("/api/summary", json={"report": REPORT}).json()
    assert data["owasp_breakdown"] == [{"category": "A05:2025 Injection", "count": 2},
                                       {"category": "A04:2025 Cryptographic Failures", "count": 1}]
    assert [(p["title"].split(":")[0], p["count"]) for p in data["phases"]] == [("Phase 1", 2), ("Phase 2", 1), ("Phase 4", 1)]


def test_latest_evaluation_missing_and_present(client, tmp_path, monkeypatch):
    monkeypatch.setenv("EVAL_RESULTS_DIR", str(tmp_path))
    assert client.get("/api/evaluation/latest").status_code == 404
    sample = {"sample": "a.py", "language": "python", "complexity": "simple", "labels": 2, "score_before": 40,
              "remediation": {"score_after": 90},
              "detection": {"security": {"tp": 1, "fn": 0}, "quality": {"tp": 0, "fn": 1}}}
    (tmp_path / "evaluation_20261219_1000.json").write_text(json.dumps(
        {"run": "2026-12-19T10:00", "summary": {"security": {"recall": 1.0}}, "rag": {}, "samples": [sample]}))
    data = client.get("/api/evaluation/latest").json()
    assert data["samples"][0] == {"sample": "a.py", "language": "python", "complexity": "simple", "score_before": 40,
                                  "score_after": 90, "found": 1, "missed": 1, "labels": 2}


class FakeRetriever:
    class embedder:
        name = "fake"

    def search(self, query, k=5, category=None):
        return []


def test_evaluation_can_be_started_from_the_portal(client, monkeypatch):
    import threading
    import evaluation.run as run_module
    from app.agents import llm

    finished = threading.Event()

    def fake_run(delay, progress):
        progress(0, 2, "a.py")
        progress(2, 2, None)
        finished.set()
        return Path("evaluation_20261219_120000.json")

    monkeypatch.setattr(llm, "has_api_key", lambda: True)
    monkeypatch.setattr(run_module, "run_evaluation", fake_run)
    api_extra._eval_state["running"] = False
    r = client.post("/api/evaluation/run", json={"delay": 0})
    assert r.status_code == 202 and r.json()["running"] is True
    assert finished.wait(5)
    for _ in range(50):
        state = client.get("/api/evaluation/status").json()
        if not state["running"]:
            break
        threading.Event().wait(0.05)
    assert state["running"] is False and state["error"] is None
    assert state["file"] == "evaluation_20261219_120000.json" and state["done"] == 2


def test_evaluation_run_needs_a_key_and_runs_once(client, monkeypatch):
    from app.agents import llm

    monkeypatch.setattr(llm, "has_api_key", lambda: False)
    assert client.post("/api/evaluation/run").status_code == 400
    monkeypatch.setattr(llm, "has_api_key", lambda: True)
    api_extra._eval_state["running"] = True
    try:
        assert client.post("/api/evaluation/run").status_code == 409
    finally:
        api_extra._eval_state["running"] = False
