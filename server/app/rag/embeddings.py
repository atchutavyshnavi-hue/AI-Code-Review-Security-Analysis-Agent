"""Embedding models: turn text into vectors.

Two backends are provided:

- "sentence-transformers" (default): the all-MiniLM-L6-v2 model, a small free
  model that understands meaning ("database attack" is close to "SQL injection").
  It is downloaded from Hugging Face the first time it runs (~90 MB), then works offline.
- "hashing": a simple keyword-based embedder with no download. It only matches
  shared words, so it is less accurate. Use it when the model cannot be
  downloaded (no internet) or for fast tests.

The backend is chosen with the EMBEDDING_BACKEND setting. "auto" tries
sentence-transformers and falls back to hashing with a warning.
"""

from __future__ import annotations

import logging
import math
import re
import zlib
from collections import Counter
from typing import Protocol

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class Embedder(Protocol):
    name: str  # stored with the index so a mismatched query model is detected

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = DEFAULT_MODEL):
        from sentence_transformers import SentenceTransformer  # imported lazily: heavy

        self.model = SentenceTransformer(model_name)
        self.name = f"sentence-transformers:{model_name}"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = self.model.encode(
            texts, batch_size=32, normalize_embeddings=True, show_progress_bar=len(texts) > 64
        )
        return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.model.encode([text], normalize_embeddings=True)[0].tolist()


_STOPWORDS = set(
    "a an and are as at be by can do does for from has have how i in is it its me my not of on or "
    "should so that the this to use used using what when which with you your".split()
)


class HashingEmbedder:
    """Keyword vectors via the hashing trick (unigrams + bigrams, log term frequency)."""

    def __init__(self, dim: int = 4096):
        self.dim = dim
        self.name = f"hashing:{dim}"

    def _vector(self, text: str) -> list[float]:
        words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOPWORDS]
        words = [_stem(w) for w in words]
        features = words + [f"{a}_{b}" for a, b in zip(words, words[1:])]
        vec = [0.0] * self.dim
        for feature, count in Counter(features).items():
            h = zlib.crc32(feature.encode())
            sign = 1.0 if (h >> 31) & 1 else -1.0
            vec[h % self.dim] += sign * (1.0 + math.log(count))
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


def _stem(word: str) -> str:
    """Very small suffix stripper so 'injections'/'injection' and 'hashing'/'hash' match."""
    for suffix in ("ations", "ation", "ings", "ing", "ies", "es", "s", "ed"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def get_embedder(backend: str = "auto", model_name: str = DEFAULT_MODEL) -> Embedder:
    backend = backend.lower()
    if backend == "hashing":
        return HashingEmbedder()
    if backend in ("sentence-transformers", "auto"):
        try:
            return SentenceTransformerEmbedder(model_name)
        except Exception as exc:  # no internet, package missing, etc.
            if backend == "sentence-transformers":
                raise RuntimeError(
                    f"Could not load the embedding model {model_name}: {exc}. "
                    "Check your internet connection for the first download, "
                    "or set EMBEDDING_BACKEND=hashing."
                ) from exc
            logger.warning(
                "Could not load %s (%s). Falling back to the keyword-based hashing embedder.",
                model_name,
                exc,
            )
            return HashingEmbedder()
    raise ValueError(f"Unknown EMBEDDING_BACKEND: {backend}")
