"""FastAPI app: AI Code Review & Security Analysis Agent (Milestones 1-4).

Run with:  uvicorn app.main:app --reload   (from the backend folder)
API docs:  http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import json
from pathlib import Path, PurePath

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import config
from app.models import (
    ErrorResponse,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    Submission,
    SubmissionCreate,
)
from app.submission.service import (
    SubmissionError,
    build_submission,
    check_code,
    normalise_language,
)
from dataclasses import asdict
from typing import Literal

from pydantic import BaseModel

from app.agents.llm import has_api_key
from app.agents.orchestrator import run_review, run_syntax_review
from app.api_extra import router as extra_router
from app.submission.detector import detect_language
from app.submission.storage import SubmissionStore
from app.submission.validator import EXTENSION_TO_LANGUAGE, language_from_filename, validate

app = FastAPI(
    title="AI Code Review & Security Analysis Agent",
    version="1.0.0",
    description="Multi-agent code review for Python and Java: syntax and compile checks, code quality and "
    "OWASP security agents, verified corrected code, PR summary, PDF report and a code assistant.",
)

# Lets a browser frontend (e.g. React on another port) call the API during development.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

store = SubmissionStore(config.DATABASE_PATH)

# Milestone 3 routes: PR summary and conversational assistant.
app.include_router(extra_router)

_RESPONSES = {
    400: {"model": ErrorResponse, "description": "Empty code or unsupported language"},
    413: {"model": ErrorResponse, "description": "Code or file too large"},
    422: {"model": Submission, "description": "Syntax error: the submission is returned with syntax_error filled in"},
}


@app.exception_handler(SubmissionError)
async def _submission_error_handler(_request, exc: SubmissionError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


def _respond(submission: Submission) -> JSONResponse:
    """Save the submission; 201 if valid, 422 (with the error details) if not."""
    store.save(submission)
    status = 201 if submission.is_valid else 422
    return JSONResponse(status_code=status, content=submission.model_dump(mode="json"))


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


class DetectRequest(BaseModel):
    code: str


@app.post("/api/detect")
def detect(body: DetectRequest) -> dict:
    """Guess whether pasted code is Python or Java."""
    result = detect_language(body.code)
    return {"language": result.language, "confidence": result.confidence, "note": result.note}


class ReviewRequest(BaseModel):
    code: str
    language: Literal["python", "java"]
    with_fix: bool = True  # set to False to skip the corrected-code step


@app.post("/api/reviews")
def create_review(body: ReviewRequest) -> dict:
    """Check syntax, then run the Code Analysis and Security agents with Gemini."""
    if not body.code.strip():
        raise HTTPException(status_code=400, detail="Code is empty")
    if not has_api_key():
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY is not set in backend/.env")

    check = validate(body.code, body.language)
    if not check.is_valid:
        # Still produce a corrected version: the syntax error is reported as a finding.
        return run_syntax_review(body.code, body.language, check.error, body.with_fix)
    return run_review(body.code, body.language, body.with_fix)


@app.post("/api/submissions", response_model=Submission, status_code=201, responses=_RESPONSES)
def submit_pasted_code(body: SubmissionCreate):
    """Submit code pasted into the editor."""
    language = normalise_language(body.language)
    code = check_code(body.code, config.MAX_CODE_BYTES)
    return _respond(build_submission(code, language, source="paste"))


@app.post(
    "/api/submissions/upload",
    response_model=Submission,
    status_code=201,
    responses={**_RESPONSES, 415: {"model": ErrorResponse, "description": "Not a .py or .java file"}},
)
async def submit_uploaded_file(
    file: UploadFile = File(..., description="A .py or .java source file"),
    language: str | None = Form(None, description="Optional; detected from the extension if omitted"),
):
    """Submit a .py or .java file."""
    filename = PurePath(file.filename or "").name  # drop any client-side folder path
    detected = language_from_filename(filename)
    if detected is None:
        allowed = " or ".join(EXTENSION_TO_LANGUAGE)
        raise SubmissionError(415, f"Upload a {allowed} file")
    if language and normalise_language(language) != detected:
        raise SubmissionError(400, f"The file extension does not match the selected language ({language})")

    raw = await file.read(config.MAX_CODE_BYTES + 1)
    if len(raw) > config.MAX_CODE_BYTES:
        raise SubmissionError(413, f"File is too large (limit {config.MAX_CODE_BYTES // 1024} KB)")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SubmissionError(400, "The file must be UTF-8 text")

    code = check_code(text, config.MAX_CODE_BYTES)
    return _respond(build_submission(code, detected, source="upload", filename=filename))


@app.get("/api/submissions/{submission_id}", response_model=Submission)
def get_submission(submission_id: str):
    submission = store.get(submission_id)
    if submission is None:
        raise HTTPException(status_code=404, detail="Submission not found")
    return submission


@app.delete("/api/submissions/{submission_id}", status_code=204)
def delete_submission(submission_id: str):
    """Delete a stored submission (privacy requirement NFR8)."""
    if not store.delete(submission_id):
        raise HTTPException(status_code=404, detail="Submission not found")


# ---------- Knowledge base (Task 4) ----------

_retriever = None


def get_retriever():
    """Create the retriever on first use, so the API starts even before the index is built."""
    global _retriever
    if _retriever is None:
        from app.rag.retriever import KnowledgeBaseNotReady, Retriever

        try:
            _retriever = Retriever(config.VECTOR_STORE_DIR, backend=config.EMBEDDING_BACKEND, model=config.EMBEDDING_MODEL)
        except KnowledgeBaseNotReady as exc:
            raise HTTPException(status_code=503, detail=str(exc))
    return _retriever


@app.post("/api/knowledge/search", response_model=KnowledgeSearchResponse)
def search_knowledge_base(body: KnowledgeSearchRequest):
    """Find the knowledge base chunks most relevant to a question."""
    if not body.query.strip():
        raise SubmissionError(400, "Query is empty")
    retriever = get_retriever()
    hits = retriever.search(body.query, k=body.k, category=body.category)
    return {"query": body.query, "results": [h.to_dict() for h in hits]}


@app.get("/api/knowledge/stats")
def knowledge_base_stats():
    """What is in the index: documents, chunk counts and the embedding model used."""
    manifest_path = Path(config.VECTOR_STORE_DIR) / "manifest.json"
    if not manifest_path.exists():
        raise HTTPException(status_code=503, detail="The knowledge base has not been built yet. Run: python -m app.rag.ingest")
    return json.loads(manifest_path.read_text(encoding="utf-8"))
