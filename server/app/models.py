"""Pydantic data models (see the Task 2 system design, Section 4)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SubmissionCreate(BaseModel):
    """Body of POST /api/submissions (pasted code)."""

    language: str = Field(description='"python" or "java"', examples=["python"])
    code: str = Field(description="The source code to review")


class SyntaxErrorInfo(BaseModel):
    message: str
    line: int | None = None
    column: int | None = None


class Submission(BaseModel):
    submission_id: str
    language: Literal["python", "java"]
    source: Literal["paste", "upload"]
    filename: str | None = None
    code: str
    line_count: int
    is_valid: bool
    syntax_error: SyntaxErrorInfo | None = None
    created_at: datetime


class ErrorResponse(BaseModel):
    detail: str


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(examples=["How do I prevent SQL injection in Java?"])
    k: int = Field(default=5, ge=1, le=20, description="Number of chunks to return")
    category: str | None = Field(default=None, examples=["A05:2025 Injection"], description="Optional OWASP category filter")


class KnowledgeChunkResult(BaseModel):
    chunk_id: str
    text: str
    score: float
    source: str
    section: str
    url: str
    category: str


class KnowledgeSearchResponse(BaseModel):
    query: str
    results: list[KnowledgeChunkResult]
