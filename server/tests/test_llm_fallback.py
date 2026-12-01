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
