"""Application settings, read from environment variables (or a .env file)."""

import os
from pathlib import Path

try:  # optional: load backend/.env if python-dotenv is installed
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent

# SQLite database file for submissions (later also reviews and findings).
DATABASE_PATH = os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "app.db"))

# Largest accepted file or pasted code, in bytes (100 KB by default).
MAX_CODE_BYTES = int(os.getenv("MAX_CODE_BYTES", str(100 * 1024)))

# ---------- Knowledge base / RAG (Task 4) ----------
KNOWLEDGE_BASE_DIR = os.getenv("KNOWLEDGE_BASE_DIR", str(BASE_DIR / "knowledge_base"))
VECTOR_STORE_DIR = os.getenv("VECTOR_STORE_DIR", str(BASE_DIR / "data" / "chroma"))
# "auto" (try sentence-transformers, fall back to hashing), "sentence-transformers" or "hashing"
EMBEDDING_BACKEND = os.getenv("EMBEDDING_BACKEND", "auto")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
CHUNK_TOKENS = int(os.getenv("CHUNK_TOKENS", "500"))
CHUNK_OVERLAP_TOKENS = int(os.getenv("CHUNK_OVERLAP_TOKENS", "75"))
