"""Finds, for each finding, the matching lines in the corrected code.

The Remediation Agent rewrites the whole file, so a fix can move lines up or down.
A line-by-line comparison (difflib) of the original and the corrected code finds the
block that replaced the finding's line, so the portal can show "Error lines" and
"Fixed code" side by side.
"""

from __future__ import annotations

from difflib import SequenceMatcher

CONTEXT = 2       # unchanged lines shown above and below the changed block
NEARBY = 2        # how far from the finding's line a change may start and still belong to it
MAX_CHANGED = 14  # longest changed block shown; longer blocks are cut
MAX_NEARBY_INSERT = 4  # an added block longer than this next to the line is treated as new code
FOCUS_ABOVE = 4   # in a changed block longer than this, show only the lines most like the original
MIN_SIMILARITY = 0.3  # below this, the line was rewritten beyond recognition


def _opcodes(original: list[str], corrected: list[str]):
    # Compare stripped lines, so indentation-only differences don't hide the real change.
    a = [line.strip() for line in original]
    b = [line.strip() for line in corrected]
    return SequenceMatcher(None, a, b, autojunk=False).get_opcodes()


def _nearest_change(opcodes, index: int):
    """The changed block that covers or is closest to the original line index, within NEARBY lines.

    A block that only adds lines (insert) next to the finding counts only if it is short: a long
    added block is usually new code (a new method or class), not the fix for this line.
    """
    best, best_distance = None, None
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            continue
        if i1 <= index < i2:
            return (tag, i1, i2, j1, j2)
        if tag == "insert" and j2 - j1 > MAX_NEARBY_INSERT:
            continue
        distance = i1 - index if i1 > index else index - (i2 - 1 if i2 > i1 else i1)
        if distance <= NEARBY and (best_distance is None or distance < best_distance):
            best, best_distance = (tag, i1, i2, j1, j2), distance
    return best


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.strip(), b.strip(), autojunk=False).ratio()


def _focus(original_line: str, fixed: list[str], j1: int, j2: int) -> tuple[list[int], float]:
    """Inside a long changed block, the corrected line most like the original line, with its
    changed neighbours, and how similar it is (0 to 1)."""
    if j2 - j1 <= FOCUS_ABOVE:
        best = max(range(j1, j2), key=lambda j: _similarity(original_line, fixed[j]))
        return list(range(j1, j2)), _similarity(original_line, fixed[best])
    best = max(range(j1, j2), key=lambda j: _similarity(original_line, fixed[j]))
    return [best], _similarity(original_line, fixed[best])


def _mapped_line(opcodes, index: int) -> int | None:
    """The corrected-code index of an unchanged original line."""
    for tag, i1, i2, j1, _ in opcodes:
        if tag == "equal" and i1 <= index < i2:
            return j1 + (index - i1)
    return None


def fix_snippet(code: str, corrected: str, line: int | None) -> dict | None:
    """Lines of the corrected code that correspond to the finding's line.

    Returns {"start": first line number shown, "lines": [...], "changed": [line numbers],
    "note": str} or None when there is nothing to show.
    """
    if not line or not corrected:
        return None
    original = code.splitlines()
    fixed = corrected.splitlines()
    index = line - 1
    if not 0 <= index < max(len(original), 1):
        return None
    opcodes = _opcodes(original, fixed)
    change = _nearest_change(opcodes, index)

    if change:
        tag, _, _, j1, j2 = change
        note = ""
        if tag == "delete" or j1 == j2:
            changed = []
            note = "The line was removed in the corrected code."
        else:
            changed, similarity = _focus(original[index], fixed, j1, min(j2, j1 + 60))
            changed = changed[:MAX_CHANGED]
            if similarity < MIN_SIMILARITY and j2 - j1 > FOCUS_ABOVE:
                note = "This part was rewritten; compare with the Corrected code panel."
        anchor_start, anchor_end = (changed[0], changed[-1] + 1) if changed else (j1, j1)
    else:
        mapped = _mapped_line(opcodes, index)
        if mapped is None:
            return None
        changed = []
        note = "This line is unchanged in the corrected code; the fix may be elsewhere."
        anchor_start, anchor_end = mapped, mapped + 1

    start = max(0, anchor_start - CONTEXT)
    end = min(len(fixed), anchor_end + CONTEXT)
    if start >= end:
        return None
    return {
        "start": start + 1,
        "lines": fixed[start:end],
        "changed": [j + 1 for j in changed],
        "note": note,
    }


def attach_fix_snippets(findings: list[dict], code: str, fix: dict | None) -> None:
    """Add a "fixed" entry to each finding (None when no corrected code is available)."""
    corrected = (fix or {}).get("corrected_code") or ""
    for f in findings:
        f["fixed"] = fix_snippet(code, corrected, f.get("line")) if corrected else None
