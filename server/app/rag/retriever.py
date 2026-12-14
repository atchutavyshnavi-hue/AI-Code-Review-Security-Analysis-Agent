"""Retrieve the most relevant knowledge base chunks for a question or finding.

Used by the Remediation Agent and the Conversational Code Assistant (later
sprints), and by the /api/knowledge/search endpoint for testing now.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from app.rag.embeddings import DEFAULT_MODEL, Embedder, get_embedder
from app.rag.vector_store import VectorStore


class KnowledgeBaseNotReady(RuntimeError):
    pass


# Query expansion (Milestone 4): developers and the OWASP documents often use different words
# for the same problem ("hardcoded password" vs "secrets management"). When a query matches a
# pattern, the OWASP terms are added to it before searching.
QUERY_EXPANSIONS: list[tuple[str, str]] = [
    (r"hard-?coded|api[ _-]?key|access key|secret|credential|password.*(source|code)|(source|code).*password|committed",
     "secrets management store secrets vault environment variables"),
    (r"stack ?trace|exception|error message|error handling", "error handling exception handling"),
    (r"escap|html|xss|output encoding|innerhtml|template|render", "cross site scripting XSS output encoding"),
    (r"csrf|request forgery", "cross-site request forgery CSRF token"),
    (r"shell|os\.system|runtime\.exec|subprocess|command", "OS command injection defense"),
    (r"\bsql\b|query|prepared statement|jdbc|cursor\.execute|execute\(|statement", "SQL injection prevention query parameterization"),
    (r"pickle|deserializ|objectinputstream|yaml\.load", "deserialization untrusted data"),
    (r"\blog(s|ging)?\b|audit", "logging security events"),
    (r"validat|allow-?list|whitelist|sanitiz", "input validation allowlist"),
    (r"authoriz|access control|idor|permission|another user", "authorization access control"),
    (r"hash.*password|password.*hash|bcrypt|argon|md5|sha-?1", "password storage hashing"),
    (r"debug|default password|misconfig", "security misconfiguration"),
    (r"encrypt|aes|cipher|\bkeys?\b", "cryptographic storage"),
    (r"upload", "file upload"),
    (r"session|cookie", "session management"),
    (r"brute.?force|login attempts|authenticat|mfa", "authentication"),
]

_STOPWORDS = {
    "the", "a", "an", "and", "or", "to", "of", "in", "on", "for", "with", "how", "do", "i", "is",
    "what", "should", "my", "be", "it", "this", "that", "use", "can", "from", "by", "are", "code",
    "user", "data", "into", "before", "instead", "where", "which", "like", "not", "when",
}


def expand_query(query: str) -> str:
    """Add OWASP vocabulary to the query when it matches a known pattern."""
    lowered = query.lower()
    extra = [terms for pattern, terms in QUERY_EXPANSIONS if re.search(pattern, lowered)]
    return f"{query} {' '.join(extra)}" if extra else query


def _query_words(query: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", query.lower()) if len(w) > 2 and w not in _STOPWORDS}


@dataclass
class RetrievedChunk:
    chunk_id: str
    text: str
    score: float
    source: str
    section: str
    url: str
    category: str

    def to_dict(self) -> dict:
        return asdict(self)


class Retriever:
    def __init__(self, persist_dir: str, embedder: Embedder | None = None, backend: str = "auto", model: str | None = None):
        self.store = VectorStore(persist_dir)
        if not self.store.exists():
            raise KnowledgeBaseNotReady(
                "The knowledge base has not been built yet. Run: python -m app.rag.ingest"
            )
        indexed_with = self.store.embedder_name()
        if embedder is None:
            # Use the same kind of embedder the index was built with.
            if indexed_with and indexed_with.startswith("hashing"):
                backend = "hashing"
            embedder = get_embedder(backend, model or DEFAULT_MODEL)
        if indexed_with and embedder.name != indexed_with:
            raise KnowledgeBaseNotReady(
                f"The index was built with {indexed_with} but the query embedder is {embedder.name}. "
                "Rebuild the index with: python -m app.rag.ingest"
            )
        self.embedder = embedder

    def search(
        self,
        query: str,
        k: int = 5,
        category: str | None = None,
        min_score: float | None = None,
        per_doc: int = 2,
    ) -> list[RetrievedChunk]:
        """Return the k most relevant chunks.

        The query is expanded with OWASP vocabulary, more candidates than needed are fetched,
        chunks whose document title matches the query get a small boost, and at most `per_doc`
        chunks come from one document, so the results cover several documents.
        Chunks scoring below min_score (after the boost) are dropped.
        """
        where = {"category": category} if category else None
        expanded = expand_query(query)
        candidates = self.store.search(self.embedder.embed_query(expanded), k=max(k * 4, 20), where=where)

        words = _query_words(expanded)
        ranked = []
        for h in candidates:
            title = h.metadata.get("source", "").lower()
            title_words = set(re.findall(r"[a-z]+", title))
            boost = 0.05 * min(len(words & title_words), 3)
            ranked.append((h.score + boost, h))
        ranked.sort(key=lambda pair: pair[0], reverse=True)

        results: list[RetrievedChunk] = []
        per_doc_count: dict[str, int] = {}
        for score, h in ranked:
            doc_id = h.chunk_id.rsplit("-", 1)[0]
            if per_doc_count.get(doc_id, 0) >= per_doc:
                continue
            if min_score is not None and score < min_score:
                continue
            per_doc_count[doc_id] = per_doc_count.get(doc_id, 0) + 1
            results.append(
                RetrievedChunk(
                    chunk_id=h.chunk_id,
                    text=h.text,
                    score=round(score, 4),
                    source=h.metadata.get("source", ""),
                    section=h.metadata.get("section", ""),
                    url=h.metadata.get("url", ""),
                    category=h.metadata.get("category", ""),
                )
            )
            if len(results) == k:
                break
        return results

    def format_context(self, chunks: list[RetrievedChunk]) -> str:
        """Join retrieved chunks into a context block for an LLM prompt, with numbered sources."""
        parts = [
            f"[{i}] {c.source} — {c.section}\n{c.text}" for i, c in enumerate(chunks, start=1)
        ]
        return "\n\n---\n\n".join(parts)

    def count(self) -> int:
        return self.store.count()
