"""Milestone 3 routes: the PR Summary Agent and the Conversational Code Assistant."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import config
from app.agents.assistant import answer_question
from app.agents.pr_summary import build_summary

router = APIRouter()

_retriever = None


def get_retriever():
    """Create the knowledge base retriever on first use (same settings as main.py)."""
    global _retriever
    if _retriever is None:
        from app.rag.retriever import KnowledgeBaseNotReady, Retriever

        try:
            _retriever = Retriever(config.VECTOR_STORE_DIR, backend=config.EMBEDDING_BACKEND, model=config.EMBEDDING_MODEL)
        except KnowledgeBaseNotReady as exc:
            raise HTTPException(status_code=503, detail=str(exc))
    return _retriever


class SummaryRequest(BaseModel):
    report: dict = Field(description="The JSON returned by POST /api/reviews")


class AssistantRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    report: dict = Field(default_factory=dict, description="The review the user is looking at")
    code: str = Field(default="", max_length=100_000, description="The code that was reviewed")
    k: int = Field(default=3, ge=1, le=5)


@router.post("/api/summary")
def pr_summary(body: SummaryRequest) -> dict:
    """Build a pull-request style summary from a review report. No LLM call."""
    return build_summary(body.report)

@router.post("/api/assistant")
def assistant(body: AssistantRequest) -> dict:
    """Answer a follow-up question with the LLM, using the code, the findings and the knowledge base."""
    passages: list[dict] = []
    try:
        hits = get_retriever().search(body.question, k=body.k, category=None)
        passages = [{"text": h.text} for h in hits]
    except HTTPException:
        pass  # the knowledge base is optional background for the model

    result = answer_question(
        body.question,
        body.report.get("findings") or [],
        passages,
        code=body.code,
        language=body.report.get("language", ""),
    )
    return {
        "question": body.question,
        "answer": result["answer"],
        "mode": result["mode"],
        "note": result["note"],
    }
