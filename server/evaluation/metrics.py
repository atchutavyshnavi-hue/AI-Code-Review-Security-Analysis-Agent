"""Scoring for the end-to-end evaluation (Milestone 4). Pure functions, no LLM calls."""

from __future__ import annotations

import io
import re

from app.agents.review import SEVERITIES

LINE_TOLERANCE = 3


def line_of(code: str, text: str) -> int | None:
    """The first line (1-based) that contains text."""
    for n, line in enumerate(code.splitlines(), start=1):
        if text in line:
            return n
    return None


def resolve_labels(code: str, expected: list[dict]) -> list[dict]:
    """Add the line number to each label from its 'at' text."""
    out = []
    for label in expected:
        line = line_of(code, label["at"])
        if line is None:
            raise ValueError(f"Label text not found in sample: {label['at']!r}")
        out.append({**label, "line": line})
    return out


def _agent_group(finding: dict) -> str:
    return "security" if finding.get("agent") == "security" else "quality"


def _mentions(finding: dict, keywords: list[str]) -> bool:
    text = " ".join(str(finding.get(k) or "") for k in ("category", "title", "explanation", "suggestion")).lower()
    return any(k.lower() in text for k in keywords)


def _near(finding: dict, label: dict) -> bool:
    if finding.get("line") is None:
        return True  # the agent was unsure of the line; judge by the description only
    return abs(finding["line"] - label["line"]) <= label.get("line_tolerance", LINE_TOLERANCE)


def match(findings: list[dict], labels: list[dict]) -> list[tuple[dict, dict]]:
    """One-to-one matching of findings to labels: same agent group, near the line, mentions a keyword.
    Findings closest to the label's line are preferred."""
    used: set[int] = set()
    pairs = []
    for label in labels:
        candidates = [
            (abs((f.get("line") or label["line"]) - label["line"]), i, f)
            for i, f in enumerate(findings)
            if i not in used and _agent_group(f) == label["agent"] and _near(f, label) and _mentions(f, label["keywords"])
        ]
        if candidates:
            _, i, f = min(candidates, key=lambda c: (c[0], c[1]))
            used.add(i)
            pairs.append((label, f))
    return pairs


def prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (2 * precision * recall / (precision + recall)) if precision and recall else (0.0 if tp + fp and tp + fn else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def detection_scores(findings: list[dict], labels: list[dict]) -> dict:
    """Precision, recall and F1 per agent, plus severity and OWASP agreement for security matches.

    A finding that matches no label counts as a false positive. Some of these are real issues the
    labels do not list, so precision here is a lower bound.
    """
    pairs = match(findings, labels)
    out = {}
    for group in ("security", "quality"):
        g_labels = [lb for lb in labels if lb["agent"] == group]
        g_findings = [f for f in findings if _agent_group(f) == group and f.get("agent") != "compile"]
        tp = sum(1 for lb, _ in pairs if lb["agent"] == group)
        out[group] = prf(tp, len(g_findings) - tp, len(g_labels) - tp)

    sec = [(lb, f) for lb, f in pairs if lb["agent"] == "security"]
    exact = sum(1 for lb, f in sec if f.get("severity") == lb["severity"])
    within = sum(1 for lb, f in sec if abs(SEVERITIES.index(f["severity"]) - SEVERITIES.index(lb["severity"])) <= 1)
    owasp = sum(1 for lb, f in sec if lb.get("owasp") and lb["owasp"] in str(f.get("owasp") or ""))
    out["severity"] = {"matched": len(sec), "exact": exact, "within_one": within}
    out["owasp"] = {"matched": len(sec), "correct": owasp}
    out["missed"] = [lb["type"] for lb in labels if all(lb is not p[0] for p in pairs)]
    out["matches"] = [{"label": lb["type"], "finding": f.get("title"), "line": f.get("line"),
                       "severity": f.get("severity"), "expected_severity": lb["severity"]} for lb, f in pairs]
    return out


def still_detected(findings_after: list[dict], labels: list[dict]) -> list[str]:
    """Security labels that are still reported after the fix (line numbers may have moved, so only
    the agent and keywords are compared)."""
    remaining = []
    for label in labels:
        if label["agent"] != "security":
            continue
        if any(f.get("agent") == "security" and _mentions(f, label["keywords"]) for f in findings_after):
            remaining.append(label["type"])
    return remaining


def answer_scores(answer: str, keywords: list[str], max_words: int = 180) -> dict:
    """Does the answer mention the expected fix, and is its text (code blocks excluded) short?"""
    lowered = answer.lower()
    prose = re.sub(r"```.*?```", " ", answer, flags=re.S)
    words = len(prose.split())
    return {
        "mentions_expected": any(k.lower() in lowered for k in keywords) if keywords else None,
        "words": words,
        "concise": words <= max_words,
    }


def retrieval_hit(chunk_ids: list[str], expected_docs: list[str]) -> bool | None:
    if not expected_docs:
        return None
    docs = [c.rsplit("-", 1)[0] for c in chunk_ids]
    return any(d in expected_docs for d in docs)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def report_completeness(pdf_bytes: bytes, report: dict, section_titles: list[str]) -> dict:
    """Check that the PDF has every section and every finding title."""
    from pypdf import PdfReader

    text = _norm(" ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf_bytes)).pages))
    sections = [t for t in section_titles if _norm(t) in text]
    titles = [f["title"] for f in report.get("findings") or []]
    # Titles are checked on their first 40 characters; long titles wrap inside table cells.
    found = [t for t in titles if _norm(t)[:40] in text]
    expected = len(section_titles) + len(titles)
    return {
        "sections_found": len(sections),
        "sections_expected": len(section_titles),
        "findings_found": len(found),
        "findings_expected": len(titles),
        "completeness": (len(sections) + len(found)) / expected if expected else 1.0,
    }
