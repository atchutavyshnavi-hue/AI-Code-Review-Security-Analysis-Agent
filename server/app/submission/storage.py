"""SQLite storage for submissions. Uses only the standard library."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from app.models import Submission

_SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions (
    submission_id TEXT PRIMARY KEY,
    language      TEXT NOT NULL,
    source        TEXT NOT NULL,
    filename      TEXT,
    code          TEXT NOT NULL,
    line_count    INTEGER NOT NULL,
    is_valid      INTEGER NOT NULL,
    syntax_error  TEXT,
    created_at    TEXT NOT NULL
)
"""


class SubmissionStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def save(self, sub: Submission) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO submissions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sub.submission_id,
                    sub.language,
                    sub.source,
                    sub.filename,
                    sub.code,
                    sub.line_count,
                    int(sub.is_valid),
                    json.dumps(sub.syntax_error.model_dump()) if sub.syntax_error else None,
                    sub.created_at.isoformat(),
                ),
            )

    def get(self, submission_id: str) -> Submission | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM submissions WHERE submission_id = ?", (submission_id,)
            ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["is_valid"] = bool(data["is_valid"])
        data["syntax_error"] = json.loads(data["syntax_error"]) if data["syntax_error"] else None
        return Submission(**data)

    def delete(self, submission_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM submissions WHERE submission_id = ?", (submission_id,))
        return cur.rowcount > 0
