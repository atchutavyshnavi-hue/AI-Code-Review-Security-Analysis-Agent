"""Retrieve the most relevant knowledge base chunks for a question or finding.

Used by the Remediation Agent and the Conversational Code Assistant (later
sprints), and by the /api/knowledge/search endpoint for testing now.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from app.rag.embeddings import DEFAULT_MODEL, Embedder, get_embedder
from app.rag.vector_store import VectorStore


class KnowledgeBaseNotReady(RuntimeError):
    pass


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

    def search(self, query: str, k: int = 5, category: str | None = None) -> list[RetrievedChunk]:
        where = {"category": category} if category else None
        hits = self.store.search(self.embedder.embed_query(query), k=k, where=where)
        return [
            RetrievedChunk(
                chunk_id=h.chunk_id,
                text=h.text,
                score=h.score,
                source=h.metadata.get("source", ""),
                section=h.metadata.get("section", ""),
                url=h.metadata.get("url", ""),
                category=h.metadata.get("category", ""),
            )
            for h in hits
        ]

    def format_context(self, chunks: list[RetrievedChunk]) -> str:
        """Join retrieved chunks into a context block for an LLM prompt, with numbered sources."""
        parts = [
            f"[{i}] {c.source} — {c.section}\n{c.text}" for i, c in enumerate(chunks, start=1)
        ]
        return "\n\n---\n\n".join(parts)

    def count(self) -> int:
        return self.store.count()
