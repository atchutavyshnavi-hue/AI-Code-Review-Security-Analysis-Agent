"""Tests for the Gemini -> Groq fallback. No real API calls are made."""

import pytest

from app.agents import llm


def gemini_down(prompt, timeout):
    raise llm.LLMError("Gemini returned 503")


def test_uses_groq_when_gemini_fails(monkeypatch):
    monkeypatch.setattr(llm, "_call_gemini", gemini_down)
    monkeypatch.setattr(llm, "_call_groq", lambda prompt, timeout: {"ok": True})
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    assert llm.generate_json("hello") == {"ok": True}


def test_gemini_error_is_raised_when_no_groq_key(monkeypatch):
    monkeypatch.setattr(llm, "_call_gemini", gemini_down)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(llm.LLMError, match="503"):
        llm.generate_json("hello")


def test_both_failures_are_reported(monkeypatch):
    monkeypatch.setattr(llm, "_call_gemini", gemini_down)

    def groq_down(prompt, timeout):
        raise llm.LLMError("Groq returned 429")

    monkeypatch.setattr(llm, "_call_groq", groq_down)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    with pytest.raises(llm.LLMError, match="503.*429"):
        llm.generate_json("hello")


def test_gemini_success_skips_groq(monkeypatch):
    monkeypatch.setattr(llm, "_call_gemini", lambda prompt, timeout: {"from": "gemini"})

    def must_not_run(prompt, timeout):
        raise AssertionError("Groq should not be called when Gemini works")

    monkeypatch.setattr(llm, "_call_groq", must_not_run)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    assert llm.generate_json("hello") == {"from": "gemini"}


class FakeResponse:
    def __init__(self, status, text="", headers=None, content="{}"):
        self.status_code, self.text, self.headers = status, text, headers or {}
        self._content = content

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


def test_retry_after_is_read_from_the_message_or_header():
    assert llm.retry_after_seconds(FakeResponse(429, "Please try again in 8.4375s. Need more")) == 8.4375
    assert llm.retry_after_seconds(FakeResponse(429, "try again in 1m2.5s")) == 62.5
    assert llm.retry_after_seconds(FakeResponse(429, "try again in 450ms")) == 0.45
    assert llm.retry_after_seconds(FakeResponse(429, "", {"retry-after": "3"})) == 3.0
    assert llm.retry_after_seconds(FakeResponse(429, "no hint")) is None


def test_groq_waits_and_retries_after_a_rate_limit(monkeypatch):
    answers = [FakeResponse(429, "Please try again in 4.4s."), FakeResponse(200, content='{"ok": 1}')]
    waits = []
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: answers.pop(0))
    monkeypatch.setattr(llm, "_sleep", waits.append)
    assert llm._call_groq("p", 5) == {"ok": 1}
    assert waits == [4.9]


def test_groq_does_not_wait_for_long_limits(monkeypatch):
    waits = []
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: FakeResponse(429, "Please try again in 25m3s."))
    monkeypatch.setattr(llm, "_sleep", waits.append)
    try:
        llm._call_groq("p", 5)
        raise AssertionError("expected LLMError")
    except llm.LLMError as exc:
        assert "429" in str(exc)
    assert waits == []


class GroqReply:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload
        self.text = str(payload)
        self.headers = {}

    def json(self):
        return self._payload


def ok(content):
    return GroqReply(200, {"choices": [{"message": {"content": content}}]})


def json_failed(generation=""):
    return GroqReply(400, {"error": {"code": "json_validate_failed", "message": "Failed to validate JSON.",
                                        "failed_generation": generation}})


def test_parse_json_accepts_fences_and_surrounding_text():
    assert llm._parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm._parse_json('Here it is: {"a": {"b": 2}} done') == {"a": {"b": 2}}
    with pytest.raises(llm.LLMError):
        llm._parse_json("no json here")


def test_groq_json_validate_failed_retries_without_json_mode(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    bodies = []
    replies = [json_failed(""), ok('```json\n{"corrected_code": "x = 1\\n", "changes": []}\n```')]

    def fake_post(url, headers=None, json=None, timeout=None):
        bodies.append(json)
        return replies.pop(0)

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    assert llm._call_groq("Rewrite the complete code", 5) == {"corrected_code": "x = 1\n", "changes": []}
    assert "response_format" in bodies[0] and "response_format" not in bodies[1]
    assert bodies[0]["max_tokens"] == llm.GROQ_MAX_TOKENS


def test_groq_failed_generation_is_used_when_it_parses(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(1)
        return json_failed('Sure: {"answer": "Use parameters."}')

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    assert llm._call_groq("q", 5) == {"answer": "Use parameters."}
    assert len(calls) == 1
