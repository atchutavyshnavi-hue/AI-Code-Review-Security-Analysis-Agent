"""Business logic of the Code Submission Module, kept separate from the HTTP routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.models import Submission, SyntaxErrorInfo
from app.submission.validator import SUPPORTED_LANGUAGES, validate


class SubmissionError(Exception):
    """A request that cannot be accepted. `status_code` is the HTTP code to return."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def normalise_language(language: str | None) -> str:
    lang = (language or "").strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        raise SubmissionError(400, "Only Python and Java are supported")
    return lang


def check_code(code: str, max_bytes: int) -> str:
    if code is None or not code.strip():
        raise SubmissionError(400, "No code was provided")
    if "\x00" in code:
        raise SubmissionError(400, "The code contains invalid characters")
    if len(code.encode("utf-8")) > max_bytes:
        raise SubmissionError(413, f"Code is too large (limit {max_bytes // 1024} KB)")
    return code.replace("\r\n", "\n")


def build_submission(code: str, language: str, source: str, filename: str | None = None) -> Submission:
    """Validate the code and return a Submission record (valid or not)."""
    result = validate(code, language)
    return Submission(
        submission_id=f"sub_{uuid.uuid4().hex[:12]}",
        language=language,
        source=source,
        filename=filename,
        code=code,
        line_count=max(1, len(code.splitlines())),
        is_valid=result.is_valid,
        syntax_error=SyntaxErrorInfo(**vars(result.error)) if result.error else None,
        created_at=datetime.now(timezone.utc),
    )
