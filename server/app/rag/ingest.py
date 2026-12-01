"""Build the knowledge base index: load -> clean -> chunk -> embed -> store.

Run from the backend folder:

    python -m app.rag.ingest                     # uses EMBEDDING_BACKEND from settings
    python -m app.rag.ingest --backend hashing   # no model download needed

Re-running rebuilds the index from scratch, so it is safe to run again after
adding or editing documents in knowledge_base/.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from app import config
from app.rag.chunker import chunk_document
from app.rag.embeddings import Embedder, get_embedder
from app.rag.loader import load_documents
from app.rag.vector_store import VectorStore


def build_index(
    kb_dir: str,
    persist_dir: str,
    embedder: Embedder,
    chunk_tokens: int = 500,
    overlap_tokens: int = 75,
    verbose: bool = True,
) -> dict:
    start = time.time()
    say = print if verbose else (lambda *a, **k: None)

    docs = load_documents(kb_dir)
    say(f"Loaded {len(docs)} documents from {kb_dir}")

    chunks, metas = [], []
    doc_by_id = {d.doc_id: d for d in docs}
    for doc in docs:
        for chunk in chunk_document(doc, chunk_tokens=chunk_tokens, overlap_tokens=overlap_tokens):
            chunks.append(chunk)
            metas.append(
                {
                    "doc_id": doc.doc_id,
                    "source": doc.title,
                    "section": chunk.section,
                    "url": doc.url,
                    "category": doc.category,
                    "collection": doc.collection,
                    "position": chunk.position,
                    "word_count": chunk.word_count,
                }
            )
    say(f"Split into {len(chunks)} chunks (target {chunk_tokens} tokens, overlap {overlap_tokens})")

    say(f"Embedding with {embedder.name} ...")
    vectors = embedder.embed_documents([c.embed_text for c in chunks])

    store = VectorStore(persist_dir)
    store.reset(embedder.name)
    store.add([c.chunk_id for c in chunks], [c.text for c in chunks], vectors, metas)

    manifest = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "embedder": embedder.name,
        "dimensions": len(vectors[0]) if vectors else 0,
        "chunk_tokens": chunk_tokens,
        "overlap_tokens": overlap_tokens,
        "documents": len(docs),
        "chunks": len(chunks),
        "seconds": round(time.time() - start, 1),
        "sources": sorted(
            (
                {
                    "title": d.title,
                    "url": d.url,
                    "category": d.category,
                    "chunks": sum(1 for c in chunks if c.doc_id == d.doc_id),
                }
                for d in doc_by_id.values()
            ),
            key=lambda s: s["title"],
        ),
    }
    Path(persist_dir).mkdir(parents=True, exist_ok=True)
    (Path(persist_dir) / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    say(f"Stored {len(chunks)} chunks in {persist_dir} ({manifest['seconds']} s)")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the secure coding knowledge base index.")
    parser.add_argument("--backend", default=config.EMBEDDING_BACKEND, help="auto, sentence-transformers or hashing")
    parser.add_argument("--kb-dir", default=config.KNOWLEDGE_BASE_DIR)
    parser.add_argument("--out", default=config.VECTOR_STORE_DIR)
    parser.add_argument("--chunk-tokens", type=int, default=config.CHUNK_TOKENS)
    parser.add_argument("--overlap-tokens", type=int, default=config.CHUNK_OVERLAP_TOKENS)
    args = parser.parse_args()

    embedder = get_embedder(args.backend, config.EMBEDDING_MODEL)
    build_index(args.kb_dir, args.out, embedder, args.chunk_tokens, args.overlap_tokens)


if __name__ == "__main__":
    main()
