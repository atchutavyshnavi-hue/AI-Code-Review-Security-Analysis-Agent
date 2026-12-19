"""Vector charts for the PDF report (reportlab drawings).

They use the same colours as the portal dashboard, so the report and the screen match:
errors blue, security orange, runtime risks green, suggestions amber, remediation phases purple.
Every chart also prints its numbers as text, so it reads in black-and-white print too.
"""

from __future__ import annotations

import re

from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String, Wedge
from reportlab.lib import colors

INK = colors.HexColor("#1d2433")
MUTED = colors.HexColor("#5d6778")
TRACK = colors.HexColor("#efedf5")
WHITE = colors.white

TYPE_COLORS = {
    "errors": colors.HexColor("#257de0"),
    "security": colors.HexColor("#f47230"),
    "runtime": colors.HexColor("#00b894"),
    "suggestions": colors.HexColor("#f2a600"),
}
TYPE_NAMES = {"errors": "Errors", "security": "Security", "runtime": "Runtime risks", "suggestions": "Suggestions"}
PHASE_COLOR = colors.HexColor("#6a4ce2")

# Health bands of the review score, lightest for the best band.
SCORE_BANDS = [
    (0, 40, "Critical", colors.HexColor("#f6d3d0")),
    (40, 70, "Poor", colors.HexColor("#f9e0cf")),
    (70, 90, "Needs attention", colors.HexColor("#fbedc9")),
    (90, 100, "Good", colors.HexColor("#d3efdf")),
]

OWASP_SHORT = {
    "A01": "A01 Access Control", "A02": "A02 Misconfiguration", "A03": "A03 Supply Chain",
    "A04": "A04 Cryptography", "A05": "A05 Injection", "A06": "A06 Insecure Design",
    "A07": "A07 Authentication", "A08": "A08 Integrity", "A09": "A09 Logging & Alerting",
    "A10": "A10 Exceptional Conditions",
}


def owasp_short(name: str | None) -> str:
    """'A05:2025 Injection' -> 'A05 Injection'; anything without an A-number -> 'Not classified'."""
    m = re.search(r"A(\d{1,2})", name or "")
    if not m:
        return "Not classified"
    key = f"A{int(m.group(1)):02d}"
    return OWASP_SHORT.get(key, key)


def _text(d, x, y, text, size=8.5, bold=False, color=INK, anchor="start"):
    d.add(String(x, y, text, fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size,
                 fillColor=color, textAnchor=anchor))


def score_meter(score: int | None, width: float) -> Drawing:
    """A 0-100 track split into the health bands, with a marker at the score."""
    h = 52
    d = Drawing(width, h)
    track_y, track_h = 16, 10
    for lo, hi, label, color in SCORE_BANDS:
        x0, x1 = width * lo / 100, width * hi / 100
        d.add(Rect(x0, track_y, x1 - x0 - (0 if hi == 100 else 1.5), track_h, fillColor=color, strokeColor=None))
        _text(d, (x0 + x1) / 2, 4, label, size=7.5, color=MUTED, anchor="middle")
    for tick in (0, 40, 70, 90, 100):
        if score is not None and abs(tick - score) < 6:
            continue  # the score label sits there
        _text(d, width * tick / 100, track_y + track_h + 4, str(tick), size=7, color=MUTED,
              anchor="start" if tick == 0 else "end" if tick == 100 else "middle")
    if score is not None:
        x = max(3, min(width - 3, width * score / 100))
        d.add(Line(x, track_y - 3, x, track_y + track_h + 3, strokeColor=INK, strokeWidth=2))
        d.add(Circle(x, track_y + track_h + 3, 3, fillColor=INK, strokeColor=WHITE, strokeWidth=1))
        _text(d, x, track_y + track_h + 14, f"{score}", size=9, bold=True,
              anchor="end" if x > width - 20 else "start" if x < 20 else "middle")
    return d


def donut(counts: dict, width: float, center_label: str = "findings") -> Drawing:
    """Findings by type: a ring with a 2 pt white gap between parts and a legend with counts."""
    total = sum(counts.values())
    size = 104
    d = Drawing(width, size)
    cx, cy, r, inner = size / 2, size / 2, size / 2 - 2, size / 2 - 18
    if total == 0:
        d.add(Wedge(cx, cy, r, 0, 360, radius1=inner, fillColor=TRACK, strokeColor=None))
    else:
        angle = 90.0
        parts = [(k, n) for k, n in counts.items() if n]
        for key, n in parts:
            sweep = 360.0 * n / total
            if len(parts) == 1:
                d.add(Wedge(cx, cy, r, 0, 360, radius1=inner, fillColor=TYPE_COLORS[key], strokeColor=None))
            else:
                d.add(Wedge(cx, cy, r, angle - sweep, angle, radius1=inner, fillColor=TYPE_COLORS[key],
                            strokeColor=WHITE, strokeWidth=2))
            angle -= sweep
    _text(d, cx, cy + 1, str(total), size=18, bold=True, anchor="middle")
    _text(d, cx, cy - 12, center_label, size=7.5, color=MUTED, anchor="middle")

    x = size + 24
    y = cy + 2 * 15 - 4
    for key in ("errors", "security", "runtime", "suggestions"):
        n = counts.get(key, 0)
        d.add(Rect(x, y, 8, 8, fillColor=TYPE_COLORS[key], strokeColor=None))
        _text(d, x + 14, y + 0.5, TYPE_NAMES[key], size=9)
        share = f"{n}  ({round(100 * n / total)}%)" if total else "0"
        _text(d, x + 120, y + 0.5, share, size=9, bold=True)
        y -= 15
    return d


def hbars(rows: list[tuple[str, int]], width: float, color, label_w: float = 120) -> Drawing:
    """One horizontal bar per row on a light track, with the value at the end."""
    bar_h, gap = 10, 8
    height = max(1, len(rows)) * (bar_h + gap) + 2
    d = Drawing(width, height)
    top = max([n for _, n in rows] + [1])
    usable = width - label_w - 28
    for i, (label, n) in enumerate(rows):
        y = height - (i + 1) * (bar_h + gap) + 2
        _text(d, 0, y + 2, label, size=8.5)
        d.add(Rect(label_w, y, usable, bar_h, fillColor=TRACK, strokeColor=None))
        if n:
            d.add(Rect(label_w, y, max(2, usable * n / top), bar_h, fillColor=color, strokeColor=None))
        _text(d, label_w + usable + 8, y + 2, str(n), size=8.5, bold=True)
    return d


def severity_stacked(matrix: dict, severities: list[str], width: float) -> Drawing:
    """Errors, security issues and runtime risks per severity, stacked by type, with a legend."""
    keys = ["errors", "security", "runtime"]
    bar_h, gap, label_w = 12, 8, 64
    legend_h = 18
    height = len(severities) * (bar_h + gap) + legend_h
    d = Drawing(width, height)
    totals = {s: sum(matrix[s][k] for k in keys) for s in severities}
    top = max(list(totals.values()) + [1])
    usable = width - label_w - 28

    x = label_w
    for key in keys:  # legend above the bars
        d.add(Rect(x, height - 9, 8, 8, fillColor=TYPE_COLORS[key], strokeColor=None))
        _text(d, x + 12, height - 8.5, TYPE_NAMES[key], size=8.5)
        x += 92

    for i, sev in enumerate(severities):
        y = height - legend_h - (i + 1) * (bar_h + gap) + gap
        _text(d, 0, y + 3, sev.capitalize(), size=8.5)
        d.add(Rect(label_w, y, usable, bar_h, fillColor=TRACK, strokeColor=None))
        x = label_w
        for key in keys:
            n = matrix[sev][key]
            if n:
                w = usable * n / top
                d.add(Rect(x, y, w, bar_h, fillColor=TYPE_COLORS[key], strokeColor=WHITE, strokeWidth=1))
                x += w
        _text(d, label_w + usable + 8, y + 3, str(totals[sev]), size=8.5, bold=True)
    return d
