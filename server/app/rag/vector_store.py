"""ChromaDB vector store for knowledge base chunks."""

from __future__ import annotations

from dataclasses import dataclass

import chromadb

COLLECTION_NAME = "secure_coding_kb"


@dataclass
class SearchHit:
    chunk_id: str
    text: str
    score: float  # cosine similarity, 1.0 = identical meaning
    metadata: dict


class VectorStore:
    def __init__(self, persist_dir: str):
        self.client = chromadb.PersistentClient(path=persist_dir)

    # ---------- writing ----------

    def reset(self, embedder_name: str):
        """Delete and recreate the collection (used by a full re-index)."""
        try:
            self.client.delete_collection(COLLECTION_NAME)
        except Exception:
            pass  # did not exist yet
        return self.client.create_collection(
            COLLECTION_NAME,
            embedding_function=None,  # we always pass our own vectors
            metadata={"hnsw:space": "cosine", "embedder": embedder_name},
        )

    def add(self, ids: list[str], texts: list[str], vectors: list[list[float]], metadatas: list[dict]) -> None:
        collection = self._collection()
        batch = 256
        for i in range(0, len(ids), batch):
            collection.add(
                ids=ids[i : i + batch],
                documents=texts[i : i + batch],
                embeddings=vectors[i : i + batch],
                metadatas=metadatas[i : i + batch],
            )

    # ---------- reading ----------

    def exists(self) -> bool:
        return COLLECTION_NAME in [c if isinstance(c, str) else c.name for c in self.client.list_collections()]

    def embedder_name(self) -> str | None:
        return (self._collection().metadata or {}).get("embedder")

    def count(self) -> int:
        return self._collection().count()

    def search(self, vector: list[float], k: int, where: dict | None = None) -> list[SearchHit]:
        result = self._collection().query(
            query_embeddings=[vector],
            n_results=k,
            where=where or None,
            include=["documents", "metadatas", "distances"],
        )
        hits = []
        for cid, text, meta, dist in zip(
            result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
        ):
            hits.append(SearchHit(chunk_id=cid, text=text, score=round(1.0 - dist, 4), metadata=meta))
        return hits

    def _collection(self):
        return self.client.get_collection(COLLECTION_NAME, embedding_function=None)
