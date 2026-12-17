"""The only file that talks to the LLM providers.

Gemini is tried first. If it fails (busy, quota, timeout, missing key) and a Groq key is
set in backend/.env, the same prompt is sent to Groq. Keep the generate_json() signature
when you change providers.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


# Groq's free tier allows few tokens per minute. Calls to Groq go one at a time, and when Groq
# says "Please try again in 8.4s", the call waits that long and retries (Milestone 4).
GROQ_RETRIES = 3          # retries after a rate-limit answer
GROQ_MAX_WAIT = 30.0      # longest single wait in seconds; longer waits (daily limits) fail at once
_groq_lock = threading.Lock()
_sleep = time.sleep       # replaced in tests


class LLMError(RuntimeError):
    pass


def retry_after_seconds(response) -> float | None:
    """How long Groq asks us to wait, from the retry-after header or 'try again in 1m2.5s'."""
    header = response.headers.get("retry-after")
    if header:
        try:
            return float(header)
        except ValueError:
            pass
    m = re.search(r"try again in\s+(?:(\d+)m(?!s))?\s*(?:([\d.]+)s)?\s*(?:([\d.]+)ms)?", response.text)
    if not m or not any(m.groups()):
        return None
    minutes, seconds, millis = m.groups()
    return int(minutes or 0) * 60 + float(seconds or 0) + float(millis or 0) / 1000


def has_api_key() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GROQ_API_KEY"))


def _parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"Model did not return valid JSON: {text[:200]}") from exc


def _call_gemini(prompt: str, timeout: float) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise LLMError("GEMINI_API_KEY is not set")
    model = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }
    try:
        response = httpx.post(
            GEMINI_URL.format(model=model), params={"key": api_key}, json=body, timeout=timeout
        )
    except httpx.HTTPError as exc:
        raise LLMError(f"Gemini could not be reached: {exc}") from exc
    if response.status_code != 200:
        raise LLMError(f"Gemini returned {response.status_code}: {response.text[:300]}")
    text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
    return _parse_json(text)


def _call_groq(prompt: str, timeout: float) -> dict:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise LLMError("GROQ_API_KEY is not set")
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
    }
    with _groq_lock:  # one Groq call at a time, so parallel agents do not use up the minute's tokens together
        for attempt in range(GROQ_RETRIES + 1):
            try:
                response = httpx.post(
                    GROQ_URL, headers={"Authorization": f"Bearer {api_key}"}, json=body, timeout=timeout
                )
            except httpx.HTTPError as exc:
                raise LLMError(f"Groq could not be reached: {exc}") from exc
            if response.status_code != 429 or attempt == GROQ_RETRIES:
                break
            wait = retry_after_seconds(response)
            if wait is None or wait > GROQ_MAX_WAIT:
                break  # no wait given, or a daily limit: waiting would not help
            _sleep(wait + 0.5)
    if response.status_code != 200:
        raise LLMError(f"Groq returned {response.status_code}: {response.text[:300]}")
    text = response.json()["choices"][0]["message"]["content"]
    return _parse_json(text)


def generate_json(prompt: str, timeout: float = 90.0) -> dict:
    """Ask Gemini; if that fails and a Groq key is set, ask Groq. Returns the parsed JSON."""
    try:
        return _call_gemini(prompt, timeout)
    except LLMError as first_error:
        if not os.getenv("GROQ_API_KEY"):
            raise
        try:
            return _call_groq(prompt, timeout)
        except LLMError as second_error:
            raise LLMError(f"{first_error} | Groq fallback also failed: {second_error}") from second_error
