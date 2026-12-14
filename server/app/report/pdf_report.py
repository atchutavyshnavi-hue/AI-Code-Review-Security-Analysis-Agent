"""Exportable PDF code review report (Milestone 4).

Sections:
  1. Overall code quality assessment (health, score, verdict, four quality dimensions)
  2. Findings summary
  3. Severity breakdown (table and bar chart)
  4. Remediation roadmap (findings grouped into ordered phases)
  5. Detailed findings
  6. Corrected code (verification result, changes and the code)
  7. Appendix: the reviewed code with line numbers

Built with reportlab. No LLM is called; everything comes from the review report.
"""

from __future__ import annotations

import io
from datetime import datetime

from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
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
from app.agents.review import SEVERITIES
from app.report.assessment import assess, build_roadmap, severity_matrix

# Section titles; the evaluation checks that each one is in the PDF.
SECTION_TITLES = [
    "1. Overall code quality assessment",
    "2. Findings summary",
    "3. Severity breakdown",
    "4. Remediation roadmap",
    "5. Detailed findings",
    "6. Corrected code",
    "Appendix: Reviewed code",
]

ACCENT = colors.HexColor("#5b3fe0")
INK = colors.HexColor("#1d2433")
MUTED = colors.HexColor("#5d6778")
LINE = colors.HexColor("#dfe3ea")
SOFT = colors.HexColor("#f4f5f8")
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
SECTION_NAMES = {"errors": "Errors", "security": "Security", "runtime": "Runtime risks", "suggestions": "Suggestions"}
MAX_CODE_LINES = 400
CODE_WRAP = 92

# Characters outside the built-in PDF fonts, replaced with close equivalents.
_REPLACE = {
    "‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
    "…": "...", "→": "->", "←": "<-", "≤": "<=", "≥": ">=", "•": "-",
    " ": " ", "−": "-", "·": "-", "\t": "    ",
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


def _styles():
    base = getSampleStyleSheet()
    s = {
        "title": ParagraphStyle("title", parent=base["Title"], fontName="Helvetica-Bold", fontSize=22,
                                textColor=INK, alignment=TA_LEFT, spaceAfter=2),
        "subtitle": ParagraphStyle("subtitle", parent=base["Normal"], fontSize=10, textColor=MUTED, spaceAfter=10),
        "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=14,
                             textColor=ACCENT, spaceBefore=12, spaceAfter=6),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=11,
                             textColor=INK, spaceBefore=8, spaceAfter=3),
        "body": ParagraphStyle("body", parent=base["Normal"], fontName="Helvetica", fontSize=9.5,
                               leading=13, textColor=INK),
        "small": ParagraphStyle("small", parent=base["Normal"], fontName="Helvetica", fontSize=8.5,
                                leading=11, textColor=MUTED),
        "cell": ParagraphStyle("cell", parent=base["Normal"], fontName="Helvetica", fontSize=8.5,
                               leading=11, textColor=INK),
        "cellb": ParagraphStyle("cellb", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.5,
                                leading=11, textColor=INK),
        "verdict": ParagraphStyle("verdict", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=11,
                                  leading=15, textColor=INK),
        "code": ParagraphStyle("code", parent=base["Code"], fontName="Courier", fontSize=7.5, leading=9.5,
                               textColor=INK, backColor=SOFT, borderPadding=6, leftIndent=2),
    }
    return s


def _table(rows, widths, header=True, zebra=True):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), SOFT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, MUTED)]
    if zebra:
        for r in range(2 if header else 1, len(rows), 2):
            style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#fafbfc")))
    t.setStyle(TableStyle(style))
    return t


def _sev(severity: str, st) -> Paragraph:
    color = SEVERITY_COLOR.get(severity, MUTED).hexval().replace("0x", "#")
    return Paragraph(f'<font color="{color}"><b>{esc((severity or "").upper())}</b></font>', st["cell"])


def _bar_chart(matrix: dict, width: float) -> Drawing:
    """Horizontal bars: errors, security and runtime findings per severity (suggestions excluded)."""
    rows = [(s, sum(v for k, v in matrix[s].items() if k != "suggestions")) for s in SEVERITIES]
    top = max([n for _, n in rows] + [1])
    bar_h, gap, label_w = 12, 7, 60
    height = len(rows) * (bar_h + gap) + 6
    d = Drawing(width, height)
    usable = width - label_w - 30
    for i, (sev, n) in enumerate(rows):
        y = height - (i + 1) * (bar_h + gap)
        d.add(String(0, y + 3, sev.capitalize(), fontName="Helvetica", fontSize=8.5, fillColor=INK))
        d.add(Rect(label_w, y, usable, bar_h, fillColor=SOFT, strokeColor=None))
        if n:
            d.add(Rect(label_w, y, usable * n / top, bar_h, fillColor=SEVERITY_COLOR[sev], strokeColor=None))
        d.add(String(label_w + usable + 6, y + 3, str(n), fontName="Helvetica-Bold", fontSize=8.5, fillColor=INK))
    return d


def _code_block(code: str, st, numbered: bool) -> Preformatted:
    lines = clean(code).splitlines() or [""]
    truncated = len(lines) > MAX_CODE_LINES
    out = []
    for n, line in enumerate(lines[:MAX_CODE_LINES], start=1):
        prefix = f"{n:4d} | " if numbered else ""
        pad = " " * len(prefix)
        chunks = [line[i:i + CODE_WRAP] for i in range(0, len(line), CODE_WRAP)] or [""]
        out.append(prefix + chunks[0])
        out.extend(pad + c for c in chunks[1:])
    if truncated:
        out.append(f"... {len(lines) - MAX_CODE_LINES} more lines not shown")
    return Preformatted("\n".join(out), st["code"])


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, "AI Code Review & Security Analysis Agent - Code Review Report")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def build_pdf(report: dict, code: str = "", filename: str | None = None, generated_at: datetime | None = None) -> bytes:
    """Return the PDF report as bytes."""
    st = _styles()
    findings = report.get("findings") or []
    language = (report.get("language") or "").capitalize() or "Unknown"
    generated_at = generated_at or datetime.now()
    a = assess(report)
    matrix = severity_matrix(findings)
    roadmap = build_roadmap(findings)
    fix = report.get("fix") or {}
    width = A4[0] - 36 * mm

    story = []
    story.append(Paragraph("Code Review Report", st["title"]))
    meta = [f"Language: {language}", f"Lines of code: {len(code.splitlines()) if code else '-'}",
            f"Generated: {generated_at:%d %b %Y, %H:%M}"]
    if filename:
        meta.insert(0, f"File: {filename}")
    story.append(Paragraph(esc("   |   ".join(meta)), st["subtitle"]))

    # 1. Assessment
    story.append(Paragraph(SECTION_TITLES[0], st["h1"]))
    score = "Not scored" if a["score"] is None else f"{a['score']} / 100"
    head = _table(
        [[Paragraph("<b>Health</b>", st["cell"]), Paragraph("<b>Review score</b>", st["cell"]),
          Paragraph("<b>Verdict</b>", st["cell"])],
         [Paragraph(f"<font size=13><b>{esc(a['health'])}</b></font>", st["cell"]),
          Paragraph(f"<font size=13><b>{esc(score)}</b></font>", st["cell"]),
          Paragraph(esc(a["verdict"]), st["cellb"])]],
        [width * 0.22, width * 0.22, width * 0.56], zebra=False)
    story.append(head)
    story.append(Spacer(1, 6))
    rows = [[Paragraph("<b>Dimension</b>", st["cell"]), Paragraph("<b>Rating</b>", st["cell"]),
             Paragraph("<b>Basis</b>", st["cell"])]]
    for d in a["dimensions"]:
        color = RATING_COLOR.get(d["rating"], "#1d2433")
        rows.append([Paragraph(esc(d["name"]), st["cellb"]),
                     Paragraph(f'<font color="{color}"><b>{esc(d["rating"])}</b></font>', st["cell"]),
                     Paragraph(esc(d["detail"]), st["cell"])])
    story.append(_table(rows, [width * 0.22, width * 0.18, width * 0.60]))
    story.append(Paragraph(
        "The score starts at 100 and drops for each finding: critical 25, high 10, medium 5, low 2. "
        "It estimates what the review found; it does not prove the code is correct.", st["small"]))

    # 2. Findings summary
    story.append(Paragraph(SECTION_TITLES[1], st["h1"]))
    story.append(Paragraph(esc(a["overview"]), st["body"]))
    story.append(Spacer(1, 4))
    sb = a["summary"]["section_breakdown"]
    rows = [[Paragraph(f"<b>{h}</b>", st["cell"]) for h in ("Errors", "Security", "Runtime risks", "Suggestions", "Total")],
            [Paragraph(str(sb[k]), st["cellb"]) for k in ("errors", "security", "runtime", "suggestions")]
            + [Paragraph(str(len(findings)), st["cellb"])]]
    story.append(_table(rows, [width / 5] * 5, zebra=False))
    if report.get("errors"):
        for step, message in report["errors"].items():
            story.append(Paragraph(esc(f"Note - {step} step: {message[:300]}"), st["small"]))

    # 3. Severity breakdown
    story.append(Paragraph(SECTION_TITLES[2], st["h1"]))
    rows = [[Paragraph(f"<b>{h}</b>", st["cell"]) for h in ("Severity", "Errors", "Security", "Runtime risks", "Suggestions")]]
    for sev in SEVERITIES:
        rows.append([_sev(sev, st)] + [Paragraph(str(matrix[sev][k]), st["cell"])
                                       for k in ("errors", "security", "runtime", "suggestions")])
    story.append(_table(rows, [width * 0.2] * 5))
    story.append(Spacer(1, 8))
    story.append(KeepTogether([
        Paragraph("Errors, security issues and runtime risks by severity", st["h2"]),
        _bar_chart(matrix, width),
        Paragraph("Suggestions are listed separately and are not counted in the severity totals.", st["small"]),
    ]))

    # 4. Roadmap
    story.append(Paragraph(SECTION_TITLES[3], st["h1"]))
    if not roadmap:
        story.append(Paragraph("Nothing to fix.", st["body"]))
    n = 0
    for phase in roadmap:
        block = [Paragraph(esc(phase["title"]), st["h2"]), Paragraph(esc(phase["description"]), st["small"]), Spacer(1, 3)]
        rows = [[Paragraph(f"<b>{h}</b>", st["cell"]) for h in ("#", "Severity", "Type", "Line", "Issue and action")]]
        for item in phase["items"]:
            n += 1
            rows.append([
                Paragraph(str(n), st["cell"]), _sev(item["severity"], st), Paragraph(esc(item["type"]), st["cell"]),
                Paragraph(str(item["line"] or "-"), st["cell"]),
                Paragraph(f"<b>{esc(item['title'])}</b><br/>{esc(item['action'])}", st["cell"]),
            ])
        block.append(_table(rows, [width * 0.06, width * 0.12, width * 0.14, width * 0.08, width * 0.60]))
        story.append(KeepTogether(block[:3]))
        story.append(block[3])

    # 5. Detailed findings
    story.append(Paragraph(SECTION_TITLES[4], st["h1"]))
    if not findings:
        story.append(Paragraph("No issues were found.", st["body"]))
    for key in ("errors", "security", "runtime", "suggestions"):
        items = [f for f in findings if section_of(f) == key]
        if not items:
            continue
        story.append(Paragraph(f"{SECTION_NAMES[key]} ({len(items)})", st["h2"]))
        for f in items:
            meta = " | ".join(x for x in [f.get("category"), f.get("owasp"),
                                          f"line {f['line']}" if f.get("line") else None] if x)
            color = SEVERITY_COLOR.get(f.get("severity"), MUTED).hexval().replace("0x", "#")
            card = _table([[
                Paragraph(f'<font color="{color}"><b>{esc((f.get("severity") or "").upper())}</b></font>'
                          f'&nbsp;&nbsp;<b>{esc(f.get("title"))}</b><br/>'
                          f'<font color="#5d6778" size=8>{esc(meta)}</font><br/>'
                          f'{esc(f.get("explanation"))}<br/><b>Fix:</b> {esc(f.get("suggestion"))}', st["cell"])
            ]], [width], header=False, zebra=False)
            card.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, 0), 2.5, SEVERITY_COLOR.get(f.get("severity"), MUTED)),
                                      ("BACKGROUND", (0, 0), (-1, -1), colors.white)]))
            story.append(KeepTogether([card, Spacer(1, 4)]))

    # 6. Corrected code
    story.append(PageBreak())
    story.append(Paragraph(SECTION_TITLES[5], st["h1"]))
    if not fix:
        story.append(Paragraph("No corrected version was produced for this review.", st["body"]))
    else:
        status = ("Verified: the corrected code parses and contains no unsafe calls."
                  if fix.get("verified") else f"Not verified: {fix.get('verify_message') or 'unknown reason'}")
        story.append(Paragraph(f"<b>{esc(status)}</b>", st["body"]))
        for w in fix.get("warnings") or []:
            story.append(Paragraph(esc(f"Warning: {w}"), st["small"]))
        if fix.get("changes"):
            story.append(Paragraph("Changes made", st["h2"]))
            for c in fix["changes"]:
                story.append(Paragraph(f"- {esc(c)}", st["body"]))
        if fix.get("corrected_code"):
            story.append(Spacer(1, 6))
            story.append(_code_block(fix["corrected_code"], st, numbered=True))

    # Appendix
    if code:
        story.append(PageBreak())
        story.append(Paragraph(SECTION_TITLES[6], st["h1"]))
        story.append(_code_block(code, st, numbered=True))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title="Code Review Report", author="AI Code Review Agent")
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()
