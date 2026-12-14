import os
import sys
import tempfile
from pathlib import Path
# Tests do not load the real knowledge base for the Security agent (much faster, no model download).
os.environ["SECURITY_RAG"] = "0"
import pytest

# Use a throwaway database for tests; must be set before the app is imported.
os.environ["DATABASE_PATH"] = str(Path(tempfile.mkdtemp()) / "test.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

SAMPLES = Path(__file__).parent / "samples"


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def samples():
    return SAMPLES
