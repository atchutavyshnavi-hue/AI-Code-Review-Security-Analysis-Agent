"""Milestone 3 routes: the PR Summary Agent and the Conversational Code Assistant."""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import config
from app.agents.assistant import answer_question
from app.agents.pr_summary import build_summary, section_of
from app.report.assessment import build_roadmap
from app.report.pdf_report import build_pdf

router = APIRouter()

# A passage is used only if its score is at least this share of the best passage's score.
RELEVANCE_RATIO = 0.75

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


class ReportRequest(BaseModel):
    report: dict = Field(description="The JSON returned by POST /api/reviews")
    code: str = Field(default="", max_length=200_000, description="The reviewed code, shown in the appendix")
    filename: str | None = Field(default=None, max_length=200)


@router.post("/api/report", response_class=Response)
def pdf_report(body: ReportRequest) -> Response:
    """Export the review as a PDF: assessment, summary, severity breakdown, roadmap, findings, fix."""
    if not isinstance(body.report.get("findings"), list):
        raise HTTPException(status_code=400, detail="The report has no findings list. Run a review first.")
    pdf = build_pdf(body.report, body.code, body.filename)
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", (body.filename or "code").rsplit(".", 1)[0])[:60] or "code"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="code_review_{stem}.pdf"'},
    )


@router.post("/api/summary")
def pr_summary(body: SummaryRequest) -> dict:
    """Build a pull-request style summary from a review report. No LLM call.

    Also returns the data for the dashboard charts: security findings per OWASP category
    and the number of fixes in each remediation phase.
    """
    summary = build_summary(body.report)
    findings = body.report.get("findings") or []
    owasp: dict[str, int] = {}
    for f in findings:
        if section_of(f) == "security":
            name = f.get("owasp") or "Not classified"
            owasp[name] = owasp.get(name, 0) + 1
    summary["owasp_breakdown"] = [{"category": k, "count": v}
                                  for k, v in sorted(owasp.items(), key=lambda kv: (-kv[1], kv[0]))]
    summary["phases"] = [{"title": p["title"], "timeframe": p["timeframe"], "count": len(p["items"])}
                         for p in build_roadmap(findings)]
    return summary


@router.post("/api/assistant")
def assistant(body: AssistantRequest) -> dict:
    """Answer a follow-up question with the LLM, using the code, the findings and the knowledge base."""
    passages: list[dict] = []
    try:
        hits = get_retriever().search(body.question, k=body.k, category=None)
        # Keep only passages close to the best match, so weakly related guidance is not used.
        if hits:
            best = hits[0].score
            hits = [h for h in hits if h.score >= RELEVANCE_RATIO * best]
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


# ---------- dashboard data (Milestone 4) ----------



def results_dir() -> Path:
    default = Path(__file__).resolve().parents[1] / "evaluation" / "results"
    return Path(os.getenv("EVAL_RESULTS_DIR", default))


@router.get("/api/evaluation/latest")
def latest_evaluation() -> dict:
    """The newest end-to-end evaluation results (written by python -m evaluation.run)."""
    files = sorted(results_dir().glob("evaluation_*.json"))
    if not files:
        raise HTTPException(status_code=404, detail="No evaluation results yet. Run: python -m evaluation.run --delay 30")
    data = json.loads(files[-1].read_text(encoding="utf-8"))
    samples = [{
        "sample": s["sample"], "language": s["language"], "complexity": s["complexity"],
        "score_before": s.get("score_before"),
        "score_after": (s.get("remediation") or {}).get("score_after"),
        "found": s["detection"]["security"]["tp"] + s["detection"]["quality"]["tp"],
        "missed": s["detection"]["security"]["fn"] + s["detection"]["quality"]["fn"],
        "labels": s.get("labels"),
    } for s in data.get("samples", [])]
    return {"run": data.get("run"), "file": files[-1].name, "summary": data.get("summary", {}),
            "rag": data.get("rag", {}), "samples": samples}


# ---------- Running the evaluation from the portal ----------
# One run at a time, in a background thread, so the request returns at once and the
# Evaluation tab can poll /api/evaluation/status until the new results are saved.

_eval_lock = threading.Lock()
_eval_state: dict = {"running": False, "done": 0, "total": 0, "current": None,
                     "started": None, "finished": None, "error": None, "file": None}


class EvaluationRunRequest(BaseModel):
    delay: float = Field(default=30.0, ge=0, le=120, description="Seconds to wait between AI-heavy steps")


def _run_evaluation_job(delay: float) -> None:
    from evaluation.run import run_evaluation

    def progress(done: int, total: int, name: str | None) -> None:
        _eval_state.update(done=done, total=total, current=name)

    try:
        out = run_evaluation(delay=delay, progress=progress)
        _eval_state["file"] = out.name
    except Exception as exc:  # shown in the portal instead of crashing the server
        _eval_state["error"] = str(exc)[:300]
    finally:
        _eval_state.update(running=False, current=None, finished=datetime.now().isoformat())


@router.post("/api/evaluation/run", status_code=202)
def start_evaluation(body: EvaluationRunRequest | None = None) -> dict:
    """Start the end-to-end evaluation on the labelled samples in the background."""
    from app.agents.llm import has_api_key

    if not has_api_key():
        raise HTTPException(status_code=400, detail="Set GEMINI_API_KEY or GROQ_API_KEY in server/.env first.")
    with _eval_lock:
        if _eval_state["running"]:
            raise HTTPException(status_code=409, detail="An evaluation is already running.")
        _eval_state.update(running=True, done=0, total=0, current=None, error=None, file=None,
                           started=datetime.now().isoformat(), finished=None)
        started = dict(_eval_state)
    delay = body.delay if body else 30.0
    threading.Thread(target=_run_evaluation_job, args=(delay,), daemon=True, name="evaluation").start()
    return started


@router.get("/api/evaluation/status")
def evaluation_status() -> dict:
    """Progress of the evaluation started from the portal."""
    return dict(_eval_state)
