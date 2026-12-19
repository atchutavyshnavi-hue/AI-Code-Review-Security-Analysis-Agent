"""Exportable PDF code review report (Milestone 4).

Laid out like an industry security assessment report, with the four parts Milestone 4.1 requires
(quality assessment, findings summary, severity breakdown, remediation roadmap) as sections 2 to 5:

  Cover page                           target, report ID, classification, overall result, contents
  1. Executive Summary                 verdict, key figures, key risks, recommendation
  2. Overall Code Quality Assessment   health, score, ratings for correctness, security, reliability, maintainability
  3. Findings Summary                  counts by type and a findings register with IDs, OWASP and CWE
  4. Severity Breakdown                severity x type table, chart, severity definitions and target timeframes
  5. Remediation Roadmap               findings in four phases with target timeframes
  6. Detailed Findings                 each finding with description, recommendation, vulnerable and fixed code
  7. Corrected Code                    verification result, changes, corrected code
  Appendix A: Scope and Methodology    what was reviewed, how, against which standards, limitations
  Appendix B: Reviewed Code            the submitted code with line numbers
  Disclaimer

Built with reportlab. No LLM is called; everything comes from the review report.
"""

from __future__ import annotations

import hashlib
import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    CondPageBreak,
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.agents.pr_summary import section_of
from app.report import charts
from app.agents.review import SEVERITIES
from app.report.assessment import (
    SEVERITY_DEFINITIONS,
    assess,
    build_roadmap,
    plural,
    report_ids,
    severity_matrix,
)

TOOL_NAME = "AI Code Review & Security Analysis Agent"
TOOL_VERSION = "1.0"
REPORT_TITLE = "Code Review & Security Assessment Report"
CLASSIFICATION = "Confidential - for internal use"

# Section titles; the evaluation checks that each one is in the PDF.
SECTION_TITLES = [
    "1. Executive Summary",
    "2. Overall Code Quality Assessment",
    "3. Findings Summary",
    "4. Severity Breakdown",
    "5. Remediation Roadmap",
    "6. Detailed Findings",
    "7. Corrected Code",
    "Appendix A: Scope and Methodology",
    "Appendix B: Reviewed Code",
]

NAVY = colors.HexColor("#1b2540")
ACCENT = colors.HexColor("#5b3fe0")
INK = colors.HexColor("#1d2433")
MUTED = colors.HexColor("#5d6778")
LINE = colors.HexColor("#dfe3ea")
SOFT = colors.HexColor("#f4f5f8")
CODE_BG = colors.HexColor("#f6f7f9")
SEVERITY_COLOR = {
    "critical": colors.HexColor("#b42318"),
    "high": colors.HexColor("#c4320a"),
    "medium": colors.HexColor("#b54708"),
    "low": colors.HexColor("#475467"),
}
RATING_COLOR = {
    "Pass": "#067647", "Strong": "#067647", "Good": "#067647",
    "Fair": "#b54708", "Not checked": "#5d6778", "Weak": "#c4320a", "Fail": "#b42318", "Critical risk": "#b42318",
}
HEALTH_COLOR = {"Good": "#067647", "Needs attention": "#b54708", "Poor": "#c4320a", "Critical": "#b42318",
                "Not ready": "#b42318", "Not scored": "#5d6778"}
SECTION_NAMES = {"errors": "Errors", "security": "Security", "runtime": "Runtime risks", "suggestions": "Suggestions"}
SECTION_SINGULAR = {"errors": "Error", "security": "Security", "runtime": "Runtime risk", "suggestions": "Suggestion"}
MAX_CODE_LINES = 400
CODE_WRAP = 92
SNIPPET_CONTEXT = 2

# Characters outside the built-in PDF fonts, replaced with close equivalents.
_REPLACE = {
    "‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
    "…": "...", "→": "->", "←": "<-", "≤": "<=", "≥": ">=", "•": "-",
    " ": " ", "−": "-", "·": "-", "\t": "    ",
    "‐": "-", "‑": "-", "‒": "-", "―": "-", "­": "", " ": " ",
    " ": " ", "​": "", "′": "'", "×": "x",
}


def clean(text) -> str:
    """Plain text that the built-in fonts can draw."""
    text = "" if text is None else str(text)
    for a, b in _REPLACE.items():
        text = text.replace(a, b)
    return text.encode("latin-1", "replace").decode("latin-1")


def esc(text) -> str:
    """Text for a Paragraph: cleaned and with &, <, > escaped."""
    return clean(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _hex(color) -> str:
    return "#" + color.hexval()[2:]


def _styles():
    base = getSampleStyleSheet()
    def para(name, **kw):
        return ParagraphStyle(name, parent=base["Normal"], **{"fontName": "Helvetica", "textColor": INK, **kw})
    return {
        "cover_title": para("cover_title", fontName="Helvetica-Bold", fontSize=26, leading=31, textColor=NAVY),
        "cover_sub": para("cover_sub", fontSize=12, leading=16, textColor=MUTED),
        "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=15, leading=19,
                             textColor=NAVY, spaceBefore=4, spaceAfter=8, keepWithNext=1),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=11.5, leading=15,
                             textColor=NAVY, spaceBefore=10, spaceAfter=4, keepWithNext=1),
        "body": para("body", fontSize=9.8, leading=14, alignment=TA_LEFT, spaceAfter=4),
        "small": para("small", fontSize=8.5, leading=11.5, textColor=MUTED),
        "cell": para("cell", fontSize=8.8, leading=11.5),
        "cellb": para("cellb", fontName="Helvetica-Bold", fontSize=8.8, leading=11.5),
        "cellh": para("cellh", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white),
        "label": para("label", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=MUTED),
        "tile_value": para("tile_value", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=NAVY),
        "tile_label": para("tile_label", fontSize=8, leading=10, textColor=MUTED),
        "code": ParagraphStyle("code", parent=base["Code"], fontName="Courier", fontSize=7.4, leading=9.4,
                               textColor=INK, backColor=CODE_BG, borderPadding=6, leftIndent=2, borderColor=LINE,
                               borderWidth=0.5),
    }


def _table(rows, widths, header=True, zebra=True, dark_header=True):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), NAVY if dark_header else SOFT))
    if zebra:
        for r in range(2 if header else 1, len(rows), 2):
            style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#f8f9fb")))
    t.setStyle(TableStyle(style))
    return t


def _head(cells, st):
    return [Paragraph(esc(c), st["cellh"]) for c in cells]


def _sev(severity: str, st) -> Paragraph:
    color = _hex(SEVERITY_COLOR.get(severity, MUTED))
    return Paragraph(f'<font color="{color}"><b>{esc((severity or "").upper())}</b></font>', st["cell"])


def _sev_chip(severity: str) -> Table:
    """A filled severity label."""
    t = Table([[esc((severity or "").upper())]], colWidths=[18 * mm], rowHeights=[5.2 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SEVERITY_COLOR.get(severity, MUTED)),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    return t


def _wrap_lines(lines: list[str], prefixes: list[str]) -> str:
    out = []
    for prefix, line in zip(prefixes, lines):
        pad = " " * len(prefix)
        chunks = [line[i:i + CODE_WRAP] for i in range(0, len(line), CODE_WRAP)] or [""]
        out.append(prefix + chunks[0])
        out.extend(pad + c for c in chunks[1:])
    return "\n".join(out)


def _code_block(code: str, st) -> Preformatted:
    lines = clean(code).splitlines() or [""]
    shown = lines[:MAX_CODE_LINES]
    text = _wrap_lines(shown, [f"{n:4d} | " for n in range(1, len(shown) + 1)])
    if len(lines) > MAX_CODE_LINES:
        text += f"\n... {len(lines) - MAX_CODE_LINES} more lines not shown"
    return Preformatted(text, st["code"])


def _snippet(lines: list[str], start: int, marked: set[int], marker: str, st) -> Preformatted:
    numbers = range(start, start + len(lines))
    prefixes = [f"{marker if n in marked else ' '} {n:4d} | " for n in numbers]
    return Preformatted(_wrap_lines([clean(l) for l in lines], prefixes), st["code"])


def _vulnerable_snippet(code: str, line: int | None, st):
    if not code or not line:
        return None
    lines = code.splitlines()
    if not 1 <= line <= len(lines):
        return None
    start = max(1, line - SNIPPET_CONTEXT)
    end = min(len(lines), line + SNIPPET_CONTEXT)
    return _snippet(lines[start - 1:end], start, {line}, ">", st)


def _fixed_snippet(fixed: dict | None, st):
    if not fixed or not fixed.get("lines"):
        return None
    return _snippet(fixed["lines"], fixed["start"], set(fixed.get("changed") or []), "+", st)


def _report_id(code: str, when: datetime) -> str:
    digest = hashlib.sha1(code.encode("utf-8", "replace")).hexdigest()[:6].upper()
    return f"CR-{when:%Y%m%d-%H%M}-{digest}"


class _NumberedCanvas(pdfcanvas.Canvas):
    """Adds the header and a 'Page X of Y' footer once the page count is known."""

    report_id = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self._decorate(total)
            super().showPage()
        super().save()

    def _decorate(self, total: int):
        width, height = A4
        self.saveState()
        if self._pageNumber > 1:
            self.setStrokeColor(LINE)
            self.setLineWidth(0.6)
            self.line(18 * mm, height - 12 * mm, width - 18 * mm, height - 12 * mm)
            self.setFont("Helvetica", 7.5)
            self.setFillColor(MUTED)
            self.drawString(18 * mm, height - 10 * mm, REPORT_TITLE)
            self.drawRightString(width - 18 * mm, height - 10 * mm, self.report_id)
        self.setStrokeColor(LINE)
        self.line(18 * mm, 13 * mm, width - 18 * mm, 13 * mm)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(MUTED)
        self.drawString(18 * mm, 9 * mm, f"{TOOL_NAME} v{TOOL_VERSION}  |  {CLASSIFICATION}")
        self.drawRightString(width - 18 * mm, 9 * mm, f"Page {self._pageNumber} of {total}")
        self.restoreState()


def _executive_text(a: dict, findings: list[dict], language: str, n_lines: int, filename: str | None) -> str:
    target = f"<b>{esc(filename)}</b>" if filename else "the submitted code"
    sections = a["summary"]["section_breakdown"]
    issues = sections["errors"] + sections["security"] + sections["runtime"]
    parts = [f"This report presents the automated review of {target} ({n_lines} lines of {esc(language)})."]
    if a["score"] is None and a["health"] == "Not ready":
        parts.append("The code does not parse, so the quality and security analysis could not run; "
                     "the syntax error must be fixed first.")
    elif issues == 0:
        parts.append(f"No errors, security vulnerabilities or runtime risks were found. "
                     f"The review recorded {plural(sections['suggestions'], 'suggestion')} on style, naming and design.")
    else:
        detail = []
        if sections["errors"]:
            detail.append(plural(sections["errors"], "error"))
        if sections["security"]:
            detail.append(plural(sections["security"], "security vulnerability", "security vulnerabilities"))
        if sections["runtime"]:
            detail.append(plural(sections["runtime"], "runtime risk"))
        joined = ", ".join(detail[:-1]) + (" and " if len(detail) > 1 else "") + detail[-1]
        parts.append(f"The review identified {joined}, plus {plural(sections['suggestions'], 'suggestion')}.")
        critical = [f for f in findings if f.get("severity") == "critical" and section_of(f) != "suggestions"]
        if critical:
            parts.append(f"{plural(len(critical), 'issue')} {'is' if len(critical) == 1 else 'are'} rated critical "
                         "and must be fixed before the code is merged.")
    return " ".join(parts)


def build_pdf(report: dict, code: str = "", filename: str | None = None, generated_at: datetime | None = None) -> bytes:
    """Return the PDF report as bytes."""
    st = _styles()
    findings = report.get("findings") or []
    language = (report.get("language") or "").capitalize() or "Unknown"
    generated_at = generated_at or datetime.now()
    n_lines = len(code.splitlines()) if code else 0
    a = assess(report)
    matrix = severity_matrix(findings)
    roadmap = build_roadmap(findings)
    ids = report_ids(findings)
    fix = report.get("fix") or {}
    width = A4[0] - 36 * mm
    report_id = _report_id(code or str(findings), generated_at)
    score_text = "Not scored" if a["score"] is None else f"{a['score']} / 100"
    health_color = HEALTH_COLOR.get(a["health"], "#1d2433")

    story = []

    # ---------- Cover ----------
    story.append(Spacer(1, 30 * mm))
    story.append(Paragraph(esc(REPORT_TITLE), st["cover_title"]))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(f"Automated static analysis of {esc(language)} source code", st["cover_sub"]))
    story.append(Spacer(1, 10 * mm))
    meta = [
        ("Target", filename or "Pasted code"),
        ("Language", language),
        ("Lines of code", str(n_lines) if n_lines else "-"),
        ("Report ID", report_id),
        ("Date", f"{generated_at:%d %B %Y, %H:%M}"),
        ("Prepared by", f"{TOOL_NAME} v{TOOL_VERSION}"),
        ("Classification", CLASSIFICATION),
    ]
    rows = [[Paragraph(esc(k), st["label"]), Paragraph(esc(v), st["cell"])] for k, v in meta]
    t = Table(rows, colWidths=[38 * mm, width - 38 * mm])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("TOPPADDING", (0, 0), (-1, -1), 5),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story.append(t)
    story.append(Spacer(1, 10 * mm))
    label = lambda text: Paragraph(text, st["label"])  # noqa: E731
    result = Table([
        [label("OVERALL HEALTH"), label("REVIEW SCORE"), label("VERDICT")],
        [Paragraph(f'<font size=17 color="{health_color}"><b>{esc(a["health"])}</b></font>', st["tile_value"]),
         Paragraph(f'<font size=17><b>{esc(score_text)}</b></font>', st["tile_value"]),
         Paragraph(f'<b>{esc(a["verdict"])}</b>', st["cell"])],
    ], colWidths=[width * 0.27, width * 0.25, width * 0.48])
    result.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, LINE), ("LINEBEFORE", (1, 0), (-1, -1), 0.4, LINE),
                                ("BACKGROUND", (0, 0), (-1, -1), SOFT), ("VALIGN", (0, 1), (-1, 1), "MIDDLE"),
                                ("TOPPADDING", (0, 0), (-1, 0), 9), ("BOTTOMPADDING", (0, 1), (-1, 1), 11),
                                ("LEFTPADDING", (0, 0), (-1, -1), 10)]))
    story.append(result)
    story.append(Spacer(1, 12 * mm))
    story.append(Paragraph("Contents", st["h2"]))
    for title in SECTION_TITLES + ["Disclaimer"]:
        story.append(Paragraph(esc(title), st["body"]))
    story.append(PageBreak())

    # ---------- 1. Executive Summary ----------
    story.append(Paragraph(SECTION_TITLES[0], st["h1"]))
    story.append(Paragraph(_executive_text(a, findings, language, n_lines, filename), st["body"]))
    sb = a["summary"]["section_breakdown"]
    tiles = [("Review score", score_text), ("Health", a["health"]), ("Errors", sb["errors"]),
             ("Security", sb["security"]), ("Runtime risks", sb["runtime"]), ("Suggestions", sb["suggestions"])]
    tile_row = [[Paragraph(esc(str(v)), st["tile_value"]) for _, v in tiles],
                [Paragraph(esc(k), st["tile_label"]) for k, _ in tiles]]
    tt = Table(tile_row, colWidths=[width / 6] * 6)
    tt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("LINEBEFORE", (1, 0), (-1, -1), 0.4, LINE),
                            ("BACKGROUND", (0, 0), (-1, -1), SOFT), ("TOPPADDING", (0, 0), (-1, 0), 8),
                            ("BOTTOMPADDING", (0, 1), (-1, 1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    story.append(Spacer(1, 4))
    story.append(tt)

    story.append(Paragraph("Key risks", st["h2"]))
    ordered = sorted(range(len(findings)), key=lambda i: (
        SEVERITIES.index(findings[i]["severity"]) if findings[i].get("severity") in SEVERITIES else 9,
        ["errors", "security", "runtime", "suggestions"].index(section_of(findings[i]))))
    top = [i for i in ordered if section_of(findings[i]) != "suggestions"][:3]
    if not top:
        story.append(Paragraph("No errors, vulnerabilities or runtime risks were identified.", st["body"]))
    else:
        rows = [_head(["ID", "Severity", "Issue", "Line"], st)]
        for i in top:
            f = findings[i]
            rows.append([Paragraph(ids[i], st["cellb"]), _sev(f.get("severity"), st),
                         Paragraph(esc(f.get("title")), st["cell"]), Paragraph(str(f.get("line") or "-"), st["cell"])])
        story.append(_table(rows, [width * 0.11, width * 0.13, width * 0.66, width * 0.10]))
    story.append(Paragraph("Recommendation", st["h2"]))
    story.append(Paragraph(esc(a["verdict"]) + (" A verified corrected version is provided in section 7."
                                                 if fix.get("verified") else ""), st["body"]))

    # ---------- 2. Overall Code Quality Assessment ----------
    story.append(Paragraph(SECTION_TITLES[1], st["h1"]))
    story.append(Paragraph(
        f"Overall health is <b>{esc(a['health'])}</b> with a review score of <b>{esc(score_text)}</b>. "
        + esc(a["verdict"]), st["body"]))
    rows = [_head(["Dimension", "Rating", "Basis"], st)]
    for d in a["dimensions"]:
        color = RATING_COLOR.get(d["rating"], "#1d2433")
        rows.append([Paragraph(esc(d["name"]), st["cellb"]),
                     Paragraph(f'<font color="{color}"><b>{esc(d["rating"])}</b></font>', st["cell"]),
                     Paragraph(esc(d["detail"]), st["cell"])])
    story.append(KeepTogether([
        Paragraph("Review score against the health bands", st["h2"]),
        charts.score_meter(a["score"], width),
    ]))
    story.append(Spacer(1, 6))
    story.append(_table(rows, [width * 0.22, width * 0.18, width * 0.60]))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "Review score = 100 x e^(-penalty/100), with a penalty of 25 per critical, 10 per high, 5 per medium and "
        "2 per low error, security issue or runtime risk. Suggestions are not counted. Health: Good (90 or more), "
        "Needs attention (70-89), Poor (40-69), Critical (below 40); Not ready when the code does not run. "
        "The score estimates what the review found; it does not prove the code is correct.", st["small"]))

    # ---------- 3. Findings Summary ----------
    story.append(Paragraph(SECTION_TITLES[2], st["h1"]))
    story.append(Paragraph(esc(a["overview"]), st["body"]))
    rows = [_head(["Errors", "Security", "Runtime risks", "Suggestions", "Total"], st),
            [Paragraph(str(sb[k]), st["tile_value"]) for k in ("errors", "security", "runtime", "suggestions")]
            + [Paragraph(str(len(findings)), st["tile_value"])]]
    story.append(_table(rows, [width / 5] * 5, zebra=False))
    if findings:
        story.append(KeepTogether([
            Paragraph("Findings by type", st["h2"]),
            charts.donut({k: sb[k] for k in ("errors", "security", "runtime", "suggestions")}, width,
                         "finding" if len(findings) == 1 else "findings"),
        ]))
    security = [f for f in findings if section_of(f) == "security"]
    if security:
        by_owasp: dict[str, int] = {}
        for f in security:
            key = charts.owasp_short(f.get("owasp"))
            by_owasp[key] = by_owasp.get(key, 0) + 1
        owasp_rows = sorted(by_owasp.items(), key=lambda kv: (-kv[1], kv[0]))
        story.append(KeepTogether([
            Paragraph("Security findings by OWASP Top 10:2025 category", st["h2"]),
            charts.hbars(owasp_rows, width, charts.TYPE_COLORS["security"], label_w=150),
        ]))
    story.append(Paragraph("Findings register", st["h2"]))
    if not findings:
        story.append(Paragraph("No findings.", st["body"]))
    else:
        rows = [_head(["ID", "Severity", "Title", "Type", "Reference", "Line"], st)]
        for i in sorted(ids, key=lambda i: (["ERR", "SEC", "RUN", "SUG"].index(ids[i][:3]), ids[i])):
            f = findings[i]
            ref = " / ".join(x for x in [(f.get("owasp") or "").split(" ")[0], f.get("cwe")] if x) or "-"
            rows.append([Paragraph(ids[i], st["cellb"]), _sev(f.get("severity"), st),
                         Paragraph(esc(f.get("title")), st["cell"]),
                         Paragraph(SECTION_SINGULAR[section_of(f)], st["cell"]),
                         Paragraph(esc(ref), st["cell"]), Paragraph(str(f.get("line") or "-"), st["cell"])])
        story.append(_table(rows, [width * 0.09, width * 0.11, width * 0.43, width * 0.13, width * 0.16, width * 0.08]))

    # ---------- 4. Severity Breakdown ----------
    story.append(Paragraph(SECTION_TITLES[3], st["h1"]))
    rows = [_head(["Severity", "Errors", "Security", "Runtime risks", "Suggestions", "Total"], st)]
    for sev in SEVERITIES:
        counts = [matrix[sev][k] for k in ("errors", "security", "runtime", "suggestions")]
        rows.append([_sev(sev, st)] + [Paragraph(str(n), st["cell"]) for n in counts + [sum(counts)]])
    totals = [sum(matrix[s][k] for s in SEVERITIES) for k in ("errors", "security", "runtime", "suggestions")]
    rows.append([Paragraph("Total", st["cellb"])] + [Paragraph(str(n), st["cellb"]) for n in totals + [sum(totals)]])
    story.append(_table(rows, [width * 0.20] + [width * 0.16] * 5))
    if any(section_of(f) != "suggestions" for f in findings):
        story.append(KeepTogether([
            Paragraph("Errors, security issues and runtime risks by severity", st["h2"]),
            charts.severity_stacked(matrix, list(SEVERITIES), width),
            Paragraph("Suggestions are listed separately and are not counted in the severity totals.", st["small"]),
        ]))
    story.append(Paragraph("Severity definitions", st["h2"]))
    rows = [_head(["Severity", "Definition", "Target timeframe"], st)]
    for sev, definition, timeframe in SEVERITY_DEFINITIONS:
        rows.append([_sev(sev, st), Paragraph(esc(definition), st["cell"]), Paragraph(esc(timeframe), st["cell"])])
    story.append(_table(rows, [width * 0.14, width * 0.62, width * 0.24]))

    # ---------- 5. Remediation Roadmap ----------
    story.append(Paragraph(SECTION_TITLES[4], st["h1"]))
    if not roadmap:
        story.append(Paragraph("Nothing to fix.", st["body"]))
    else:
        story.append(KeepTogether([
            Paragraph("Fixes per phase", st["h2"]),
            charts.hbars([(p["title"], len(p["items"])) for p in roadmap], width, charts.PHASE_COLOR, label_w=150),
        ]))
    for phase in roadmap:
        story.append(Paragraph(f"{esc(phase['title'])} <font color='#5d6778' size=9>(target: {esc(phase['timeframe'])})</font>",
                               st["h2"]))
        story.append(Paragraph(esc(phase["description"]), st["small"]))
        story.append(Spacer(1, 3))
        rows = [_head(["ID", "Severity", "Line", "Issue and action"], st)]
        for item in phase["items"]:
            rows.append([Paragraph(item["id"], st["cellb"]), _sev(item["severity"], st),
                         Paragraph(str(item["line"] or "-"), st["cell"]),
                         Paragraph(f"<b>{esc(item['title'])}</b><br/>{esc(item['action'])}", st["cell"])])
        story.append(_table(rows, [width * 0.09, width * 0.12, width * 0.08, width * 0.71]))

    # ---------- 6. Detailed Findings ----------
    story.append(CondPageBreak(70 * mm))  # never leave the heading alone at the foot of a page
    story.append(Spacer(1, 8))
    story.append(Paragraph(SECTION_TITLES[5], st["h1"]))
    if not findings:
        story.append(Paragraph("No issues were found.", st["body"]))
    for i in sorted(ids, key=lambda i: (["ERR", "SEC", "RUN", "SUG"].index(ids[i][:3]), ids[i])):
        f = findings[i]
        head = Table([[Paragraph(f'<b>{ids[i]}</b>', st["cellb"]), _sev_chip(f.get("severity")),
                       Paragraph(f'<b>{esc(f.get("title"))}</b>', st["cellb"])]],
                     colWidths=[16 * mm, 21 * mm, width - 37 * mm])
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (-1, -1), SOFT),
                                  ("LINEABOVE", (0, 0), (-1, 0), 1.4, SEVERITY_COLOR.get(f.get("severity"), MUTED)),
                                  ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        attrs = Table([[Paragraph("TYPE", st["label"]), Paragraph("CATEGORY", st["label"]),
                        Paragraph("OWASP 2025", st["label"]), Paragraph("CWE", st["label"]), Paragraph("LOCATION", st["label"])],
                       [Paragraph(SECTION_SINGULAR[section_of(f)], st["cell"]), Paragraph(esc(f.get("category")), st["cell"]),
                        Paragraph(esc(f.get("owasp") or "-"), st["cell"]), Paragraph(esc(f.get("cwe") or "-"), st["cell"]),
                        Paragraph(f"Line {f['line']}" if f.get("line") else "-", st["cell"])]],
                      colWidths=[width * 0.15, width * 0.22, width * 0.33, width * 0.13, width * 0.17])
        attrs.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 4), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        block = [head, Spacer(1, 3), attrs, Spacer(1, 2),
                 Paragraph("<b>Description.</b> " + esc(f.get("explanation") or "-"), st["body"]),
                 Paragraph("<b>Recommendation.</b> " + esc(f.get("suggestion") or "-"), st["body"])]
        vuln = _vulnerable_snippet(code, f.get("line"), st)
        fixed = _fixed_snippet(f.get("fixed"), st)
        story.append(KeepTogether(block))
        if vuln:
            story.append(KeepTogether([Paragraph("VULNERABLE CODE" if section_of(f) == "security" else "AFFECTED CODE",
                                                 st["label"]), Spacer(1, 3), vuln]))
        if fixed:
            story.append(Spacer(1, 5))
            story.append(KeepTogether([Paragraph("FIXED CODE", st["label"]), Spacer(1, 3), fixed]))
            if f["fixed"].get("note"):
                story.append(Paragraph(esc(f["fixed"]["note"]), st["small"]))
        story.append(Spacer(1, 10))

    # ---------- 7. Corrected Code ----------
    story.append(PageBreak())
    story.append(Paragraph(SECTION_TITLES[6], st["h1"]))
    if not fix:
        story.append(Paragraph("No corrected version was produced for this review.", st["body"]))
    else:
        verified = fix.get("verified")
        status = ("Verified: the corrected code parses and contains no unsafe calls."
                  if verified else f"Not verified: {fix.get('verify_message') or 'unknown reason'}")
        box = Table([[Paragraph(f"<b>{esc(status)}</b>", st["cell"])]], colWidths=[width])
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#ecfdf3" if verified else "#fef3f2")),
                                 ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#067647" if verified else "#b42318")),
                                 ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        story.append(box)
        if not verified:
            story.append(Paragraph("This version must not be used as is. Run the review again for a new corrected version.",
                                   st["small"]))
        for w in fix.get("warnings") or []:
            story.append(Paragraph(esc(f"Warning: {w}"), st["small"]))
        if fix.get("changes"):
            story.append(Paragraph("Changes made", st["h2"]))
            for c in fix["changes"]:
                story.append(Paragraph(f"- {esc(c)}", st["body"]))
        if fix.get("corrected_code"):
            story.append(Spacer(1, 6))
            story.append(_code_block(fix["corrected_code"], st))

    # ---------- Appendix A: Scope and Methodology ----------
    story.append(PageBreak())
    story.append(Paragraph(SECTION_TITLES[7], st["h1"]))
    rows = [_head(["Item", "Detail"], st)]
    for k, v in [
        ("Target", filename or "Code pasted into the portal"),
        ("Language and size", f"{language}, {n_lines} lines"),
        ("Review type", "Automated static analysis; the code was parsed and compiled, never executed"),
        ("Standards", "OWASP Top 10:2025, CWE (Common Weakness Enumeration), OWASP Cheat Sheet Series, "
                      + ("PEP 8" if language == "Python" else "Java code conventions" if language == "Java" else "language conventions")),
    ]:
        rows.append([Paragraph(esc(k), st["cellb"]), Paragraph(esc(v), st["cell"])])
    story.append(_table(rows, [width * 0.25, width * 0.75]))
    story.append(Paragraph("Analysis steps", st["h2"]))
    rows = [_head(["Step", "Technique"], st)]
    for k, v in [
        ("Syntax validation", "Python ast parser or javalang for Java"),
        ("Compile check", "pyflakes (undefined names) or javac (compiler errors)"),
        ("Code Analysis Agent", "LLM review for code smells, design, complexity, error handling and naming"),
        ("Security Vulnerability Agent", "LLM review for OWASP Top 10 vulnerabilities, grounded in OWASP guidance "
                                         "retrieved from a knowledge base (RAG)"),
        ("Severity calibration", "Fixed rules give each vulnerability type a consistent severity, OWASP category and CWE"),
        ("Remediation Agent", "LLM-generated corrected code, verified to parse and to contain no unsafe calls"),
    ]:
        rows.append([Paragraph(esc(k), st["cellb"]), Paragraph(esc(v), st["cell"])])
    story.append(_table(rows, [width * 0.30, width * 0.70]))
    story.append(Paragraph("Limitations", st["h2"]))
    story.append(Paragraph(
        "The review covers one source file and does not execute the code, so problems that depend on runtime "
        "configuration, other files or the deployment environment may be missed. Findings produced by the AI agents "
        "should be confirmed by a developer before changes are made.", st["body"]))
    for step, message in (report.get("errors") or {}).items():
        story.append(Paragraph(esc(f"Note - the {step} step did not complete: {message[:240]}"), st["small"]))

    # ---------- Appendix and disclaimer ----------
    if code:
        story.append(PageBreak())
        story.append(Paragraph(SECTION_TITLES[8], st["h1"]))
        story.append(_code_block(code, st))
    story.append(Spacer(1, 10))
    story.append(Paragraph("Disclaimer", st["h2"]))
    story.append(Paragraph(
        f"This report was generated automatically by the {TOOL_NAME}. It is based on static analysis and AI models, "
        "which can miss issues or report false positives. It does not guarantee that the code is free of defects or "
        "vulnerabilities, and it does not replace a manual review or a security test of the running application.",
        st["small"]))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=19 * mm,
                            title=REPORT_TITLE, author=f"{TOOL_NAME} v{TOOL_VERSION}", subject=filename or "Code review")

    canvas_class = type("ReportCanvas", (_NumberedCanvas,), {"report_id": report_id})
    doc.build(story, canvasmaker=canvas_class)
    return buffer.getvalue()
