"""Tests for the knowledge base pipeline.

They use the keyword-based hashing embedder so they run fast and offline.
"""

from pathlib import Path

import pytest

from app import config
from app.rag.chunker import chunk_document
from app.rag.embeddings import HashingEmbedder
from app.rag.evaluate import evaluate
from app.rag.ingest import build_index
from app.rag.loader import Document, clean_markdown, load_documents
from app.rag.retriever import KnowledgeBaseNotReady, Retriever

KB_DIR = config.KNOWLEDGE_BASE_DIR


@pytest.fixture(scope="module")
def index_dir(tmp_path_factory):
    out = tmp_path_factory.mktemp("chroma")
    build_index(KB_DIR, str(out), HashingEmbedder(), verbose=False)
    return str(out)


@pytest.fixture(scope="module")
def retriever(index_dir):
    return Retriever(index_dir, embedder=HashingEmbedder())


# ---------- loading and cleaning ----------

def test_loads_all_documents():
    docs = load_documents(KB_DIR)
    assert len([d for d in docs if d.collection == "top10"]) == 10
    assert len([d for d in docs if d.collection == "cheatsheet"]) >= 20
    sqli = next(d for d in docs if d.doc_id == "cs-sql_injection_prevention")
    assert sqli.title == "SQL Injection Prevention Cheat Sheet"
    assert sqli.category == "A05:2025 Injection"
    assert sqli.url.startswith("https://cheatsheetseries.owasp.org/")


def test_clean_markdown_removes_images_links_html_and_score_tables():
    md = (
        "# Title ![icon](x.png){: style=\"h\"}\n\n"
        "See the [guide](http://example.com).\n\n"
        "## Score table\n\n<table><tr><td>37</td></tr></table>\n\n"
        "## How to prevent\n\nUse <b>parameters</b>.\n"
    )
    text = clean_markdown(md)
    assert "x.png" not in text and "http://example.com" not in text
    assert "See the guide." in text
    assert "Score table" not in text and "37" not in text
    assert "Use parameters ." in text or "Use parameters." in text


def test_clean_markdown_keeps_code_blocks_untouched():
    md = "## Fix\n\n```java\nString q = \"<b>\" + name;\n```\n"
    assert 'String q = "<b>" + name;' in clean_markdown(md)


# ---------- chunking ----------

def _doc(text: str) -> Document:
    return Document("d", "Doc", text, "u", "General", "cheatsheet")


def test_chunks_respect_size_and_keep_section_path():
    body = "\n\n".join(f"Paragraph {i} " + "word " * 60 for i in range(20))
    text = "## Section A\n\n### Part 1\n\n" + body
    chunks = chunk_document(_doc(text), chunk_tokens=200, overlap_tokens=40)
    assert len(chunks) > 3
    assert all(c.word_count <= 200 * 0.75 + 60 for c in chunks)
    assert chunks[0].section == "Section A > Part 1"
    assert chunks[0].embed_text.startswith("Doc > Section A > Part 1")


def test_consecutive_chunks_overlap():
    body = "\n\n".join(f"Para{i} " + "text " * 40 for i in range(12))
    chunks = chunk_document(_doc("## S\n\n" + body), chunk_tokens=150, overlap_tokens=60)
    last_para_of_first = chunks[0].text.split("\n\n")[-1]
    assert last_para_of_first in chunks[1].text


def test_code_block_is_not_split():
    code = "```python\n" + "\n".join(f"x{i} = {i}" for i in range(30)) + "\n```"
    text = "## Example\n\nIntro " + "word " * 100 + "\n\n" + code
    chunks = chunk_document(_doc(text), chunk_tokens=200, overlap_tokens=0)
    holders = [c for c in chunks if "x0 = 0" in c.text]
    assert holders and "x29 = 29" in holders[0].text


def test_new_top_level_section_starts_new_chunk():
    text = "## First\n\n" + "alpha " * 80 + "\n\n## Second\n\n" + "beta " * 80
    chunks = chunk_document(_doc(text), chunk_tokens=500, overlap_tokens=50)
    assert [c.section for c in chunks] == ["First", "Second"]
    assert "beta" not in chunks[0].text


# ---------- index and retrieval ----------

def test_index_has_chunks_with_metadata(retriever):
    assert retriever.count() > 300
    hit = retriever.search("parameterized query", k=1)[0]
    assert hit.source and hit.section and hit.url and hit.category


def test_sql_injection_question_finds_sql_injection_guidance(retriever):
    results = retriever.search("How do I prevent SQL injection in Java?", k=3)
    assert any("SQL Injection" in r.source or "Query Parameterization" in r.source for r in results)


def test_category_filter(retriever):
    results = retriever.search("prevent attacks", k=5, category="A07:2025 Authentication Failures")
    assert results and all(r.category == "A07:2025 Authentication Failures" for r in results)


def test_retrieval_quality_meets_baseline(retriever):
    summary = evaluate(retriever, verbose=False)
    # Keyword baseline; the sentence-transformers model is expected to do better.
    assert summary["hit@5"] >= 0.8


def test_format_context_numbers_sources(retriever):
    chunks = retriever.search("password hashing", k=2)
    context = retriever.format_context(chunks)
    assert context.startswith("[1] ") and "[2] " in context


def test_missing_index_raises_clear_error(tmp_path):
    with pytest.raises(KnowledgeBaseNotReady):
        Retriever(str(tmp_path / "nothing"), embedder=HashingEmbedder())


def test_wrong_embedder_is_detected(index_dir):
    with pytest.raises(KnowledgeBaseNotReady):
        Retriever(index_dir, embedder=HashingEmbedder(dim=128))


# ---------- embedders ----------

def test_sentence_transformer_embedder_wiring(monkeypatch):
    """Checks our wrapper with a fake model, since the real one needs a download."""
    import sys
    import types

    import numpy as np

    from app.rag.embeddings import SentenceTransformerEmbedder

    class FakeModel:
        def __init__(self, name):
            self.name = name

        def encode(self, texts, normalize_embeddings=True, **kwargs):
            return np.ones((len(texts), 384)) / np.sqrt(384)

    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(SentenceTransformer=FakeModel))
    emb = SentenceTransformerEmbedder("some/model")
    assert emb.name == "sentence-transformers:some/model"
    assert len(emb.embed_documents(["a", "b"])) == 2
    assert len(emb.embed_query("a")) == 384


def test_auto_backend_falls_back_to_hashing(monkeypatch):
    import sys

    from app.rag.embeddings import get_embedder

    monkeypatch.setitem(sys.modules, "sentence_transformers", None)  # import fails
    assert get_embedder("auto").name.startswith("hashing")
    with pytest.raises(RuntimeError):
        get_embedder("sentence-transformers")


# ---------- API ----------

def test_search_endpoint(client, index_dir, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "_retriever", Retriever(index_dir, embedder=HashingEmbedder()))
    r = client.post("/api/knowledge/search", json={"query": "store passwords with bcrypt", "k": 3})
    assert r.status_code == 200
    body = r.json()
    assert len(body["results"]) == 3
    assert {"text", "score", "source", "section", "url", "category"} <= set(body["results"][0])


def test_search_endpoint_rejects_empty_query(client, index_dir, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "_retriever", Retriever(index_dir, embedder=HashingEmbedder()))
    assert client.post("/api/knowledge/search", json={"query": "  "}).status_code == 400


def test_stats_endpoint(client, index_dir, monkeypatch):
    monkeypatch.setattr(config, "VECTOR_STORE_DIR", index_dir)
    r = client.get("/api/knowledge/stats")
    assert r.status_code == 200
    assert r.json()["documents"] == len(load_documents(KB_DIR))
    assert Path(index_dir, "manifest.json").exists()
