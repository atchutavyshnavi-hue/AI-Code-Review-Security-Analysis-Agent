"""OWASP context for the Security agent (Milestone 4).

Looks at the code for risky patterns (SQL calls, shell commands, secrets, ...) and fetches
the matching OWASP guidance from the knowledge base, so the Security agent's findings and
fixes are grounded in the same guidelines the assistant uses.

Everything here is optional: if the knowledge base is not built, no context is added and
the review still runs.
"""

from __future__ import annotations

import logging
import os
import re

log = logging.getLogger(__name__)

# (pattern in the code, search query)
CODE_TOPICS: list[tuple[str, str]] = [
    (r"execute\s*\(|executeQuery|createStatement|SELECT\s|INSERT\s|UPDATE\s", "SQL injection prevention parameterized queries"),
    (r"os\.system|subprocess|Runtime\.getRuntime|ProcessBuilder|popen", "OS command injection defense"),
    (r"(password|passwd|secret|api_?key|token)\s*=\s*[\"']", "hardcoded secrets management"),
    (r"pickle\.|ObjectInputStream|yaml\.load|marshal\.", "deserialization of untrusted data"),
    (r"\beval\s*\(|\bexec\s*\(", "code injection eval user input"),
    (r"md5|sha1|MessageDigest|hashlib", "password storage hashing algorithms"),
    (r"render_template_string|innerHTML|getWriter\(\)|Markup\(|\|safe", "cross site scripting output encoding"),
    (r"open\s*\(|new File\s*\(|Paths\.get", "path traversal file access input validation"),
    (r"requests\.(get|post)|urlopen|new URL\s*\(|HttpClient", "server side request forgery"),
    (r"random\.random|random\.randint|new Random\s*\(", "insecure randomness cryptographic"),
    (r"DocumentBuilderFactory|etree|SAXParser|XMLReader", "XML external entity prevention"),
    (r"except\s*:|except Exception|catch\s*\(\s*Exception", "error handling exceptions"),
]

MAX_TOPICS = 4
PASSAGE_CHARS = 700

_retriever = None
_retriever_failed = False


def _get_retriever():
    global _retriever, _retriever_failed
    if _retriever is not None or _retriever_failed:
        return _retriever
    if os.getenv("SECURITY_RAG", "1") == "0":
        _retriever_failed = True
        return None
    try:
        from app import config
        from app.rag.retriever import Retriever

        _retriever = Retriever(config.VECTOR_STORE_DIR, backend=config.EMBEDDING_BACKEND, model=config.EMBEDDING_MODEL)
    except Exception as exc:  # knowledge base not built, model missing, ...
        log.warning("Security agent runs without OWASP context: %s", exc)
        _retriever_failed = True
    return _retriever


def topics_for(code: str) -> list[str]:
    """Search queries for the risky patterns found in the code, at most MAX_TOPICS."""
    found = [query for pattern, query in CODE_TOPICS if re.search(pattern, code, re.IGNORECASE)]
    return found[:MAX_TOPICS]


def security_context(code: str, retriever=None) -> str:
    """OWASP passages relevant to the code, as text for the prompt. Empty if unavailable."""
    retriever = retriever or _get_retriever()
    if retriever is None:
        return ""
    passages: list[str] = []
    seen: set[str] = set()
    try:
        for query in topics_for(code):
            for chunk in retriever.search(query, k=1):
                if chunk.chunk_id in seen:
                    continue
                seen.add(chunk.chunk_id)
                passages.append(f"[{chunk.source} - {chunk.section}]\n{chunk.text[:PASSAGE_CHARS]}")
    except Exception as exc:
        log.warning("OWASP context lookup failed: %s", exc)
        return ""
    return "\n\n".join(passages)
