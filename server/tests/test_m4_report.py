"""Milestone 4: PDF report, remediation roadmap and quality assessment."""

import io

from pypdf import PdfReader

from app.report.assessment import assess, build_roadmap
from app.report.pdf_report import SECTION_TITLES, build_pdf, clean

REPORT = {
    "language": "python",
    "score": 63,
    "errors": {},
    "findings": [
        {"id": "S-001", "agent": "security", "category": "SQL Injection", "owasp": "A05:2025 Injection", "line": 12,
         "severity": "critical", "title": "SQL query built with string concatenation",
         "explanation": "User input reaches the query.", "suggestion": "Use a parameterized query."},
        {"id": "Q-001", "agent": "quality", "category": "Error Handling", "owasp": None, "line": 20,
         "severity": "medium", "title": "Bare except swallows errors",
         "explanation": "Errors are hidden.", "suggestion": "Catch sqlite3.Error and log it."},
        {"id": "Q-002", "agent": "quality", "category": "Naming", "owasp": None, "line": 7,
         "severity": "low", "title": "Unclear name x", "explanation": "Hard to read.", "suggestion": "Rename x."},
    ],
    "fix": {"corrected_code": "import os\nprint(os.environ['A'])", "changes": ["Line 12: used a parameterized query"],
            "verified": True, "verify_message": ""},
}
CODE = "import sqlite3\n" * 25


def pdf_text(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)


def test_roadmap_orders_phases():
    phases = build_roadmap(REPORT["findings"])
    assert [p["title"].split(":")[0] for p in phases] == ["Phase 1", "Phase 3", "Phase 4"]
    assert phases[0]["items"][0]["title"].startswith("SQL query")


def test_assessment_verdict_and_dimensions():
    a = assess(REPORT)
    assert a["verdict"].startswith("Not ready to merge")
    ratings = {d["name"]: d["rating"] for d in a["dimensions"]}
    assert ratings == {"Correctness": "Pass", "Security": "Critical risk", "Reliability": "Good", "Maintainability": "Good"}


def test_clean_assessment_is_ready_to_merge():
    a = assess({"language": "python", "score": 100, "findings": [], "errors": {}})
    assert a["verdict"].startswith("Ready to merge")


def test_pdf_contains_every_section_and_finding():
    text = pdf_text(build_pdf(REPORT, CODE, "login.py"))
    for title in SECTION_TITLES:
        assert title in text
    for f in REPORT["findings"]:
        assert f["title"] in text
    assert "63 / 100" in text and "login.py" in text


def test_pdf_handles_syntax_error_reports_and_unicode():
    report = {"language": "java", "score": None, "errors": {}, "syntax_error": {"message": "x", "line": 1},
              "findings": [{"id": "E-001", "agent": "syntax", "category": "Syntax error", "line": 1, "severity": "critical",
                            "title": "Expected ';' → found '}'", "explanation": "“quoted”", "suggestion": "Add ;"}],
              "fix": None}
    text = pdf_text(build_pdf(report, "class A { int x = 1 }"))
    assert "Not scored" in text and "Expected ';' -> found '}'" in text
    assert "Not checked" in text and "1 error stops" in text
    assert clean("≤ —") == "<= -"


def test_report_endpoint_returns_a_pdf(client):
    r = client.post("/api/report", json={"report": REPORT, "code": CODE, "filename": "my login.py"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert 'filename="code_review_my_login.pdf"' in r.headers["content-disposition"]
    assert r.content.startswith(b"%PDF")


def test_report_endpoint_rejects_a_report_without_findings(client):
    assert client.post("/api/report", json={"report": {}}).status_code == 400


def test_report_has_ids_cwe_page_numbers_and_fixed_code():
    report = dict(REPORT)
    report["findings"] = [dict(REPORT["findings"][0], cwe="CWE-89",
                               fixed={"start": 12, "lines": ["cursor.execute(q, (name,))"], "changed": [12], "note": ""})] \
        + REPORT["findings"][1:]
    text = pdf_text(build_pdf(report, CODE, "login.py"))
    assert "SEC-01" in text and "SUG-01" in text and "CWE-89" in text
    assert "Page 1 of" in text and "FIXED CODE" in text and "Disclaimer" in text


def test_severity_rules_add_cwe():
    from app.agents.review import Finding
    from app.agents.severity import calibrate
    f = calibrate(Finding(id="X", agent="security", category="SQL Injection", line=1, severity="high",
                          title="Query built from input", explanation="", suggestion=""))
    assert f.cwe == "CWE-89"


def test_report_has_chart_headings():
    text = pdf_text(build_pdf(REPORT, CODE, "login.py"))
    for heading in ("Review score against the health bands", "Findings by type",
                    "Security findings by OWASP Top 10:2025 category",
                    "Errors, security issues and runtime risks by severity", "Fixes per phase"):
        assert heading in text


def test_clean_report_skips_empty_charts():
    text = pdf_text(build_pdf({"language": "python", "score": 100, "findings": [], "errors": {}}, "print(1)"))
    assert "Review score against the health bands" in text
    assert "Findings by type" not in text and "Fixes per phase" not in text


def test_owasp_short_names():
    from app.report.charts import owasp_short
    assert owasp_short("A05:2025 Injection") == "A05 Injection"
    assert owasp_short("A9") == "A09 Logging & Alerting"
    assert owasp_short(None) == "Not classified"
