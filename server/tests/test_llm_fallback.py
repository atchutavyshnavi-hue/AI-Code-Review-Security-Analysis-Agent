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
