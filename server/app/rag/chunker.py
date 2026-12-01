"""Split documents into overlapping, heading-aware chunks.

Rules:
- Text is split at headings first, so a chunk normally covers one topic.
- Paragraphs and code blocks are never cut in the middle unless a single
  block is larger than a whole chunk.
- Consecutive chunks share a small overlap so context is not lost at the edges.
- Each chunk remembers the heading path it came from (e.g. "Primary Defenses >
  Option 1: Use of Prepared Statements"), which is shown as its source.

Sizes are measured in words; 1 token is roughly 0.75 words for English text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.rag.loader import Document

WORDS_PER_TOKEN = 0.75


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    text: str          # chunk body as stored and shown to the LLM
    embed_text: str    # body prefixed with document title and section, used for embedding
    section: str
    position: int      # 0-based index of the chunk inside its document
    word_count: int


@dataclass
class _Unit:
    path: tuple[str, ...]
    text: str
    words: int
    is_heading: bool = False


def chunk_document(
    doc: Document,
    chunk_tokens: int = 500,
    overlap_tokens: int = 75,
    min_tokens: int = 60,
) -> list[Chunk]:
    max_words = int(chunk_tokens * WORDS_PER_TOKEN)
    overlap_words = int(overlap_tokens * WORDS_PER_TOKEN)
    min_words = int(min_tokens * WORDS_PER_TOKEN)

    units = _split_units(doc.text, max_words)
    chunks: list[Chunk] = []
    current: list[_Unit] = []

    def words_in(units_: list[_Unit]) -> int:
        return sum(u.words for u in units_)

    def flush() -> None:
        body_units = [u for u in current if not u.is_heading] or current
        if not body_units:
            return
        section_path = next((u.path for u in current if not u.is_heading), current[0].path)
        _emit(doc, chunks, current, section_path)

    for unit in units:
        starts_new_topic = unit.is_heading and len(unit.path) <= 2  # a top-level "##" section
        # A chunk that is still tiny (e.g. just a heading and one line) takes the next
        # block even if that makes it a little larger than the target size.
        too_big = words_in(current) + unit.words > max_words and words_in(current) >= min_words
        if current and (too_big or (starts_new_topic and words_in(current) >= min_words)):
            flush()
            # Overlap: carry the last paragraph(s) of the previous chunk forward,
            # but never across a new top-level section.
            carry: list[_Unit] = []
            if not starts_new_topic:
                for prev in reversed(current):
                    if prev.is_heading or words_in(carry) + prev.words > overlap_words:
                        break
                    carry.insert(0, prev)
            current = carry
        current.append(unit)
    if current:
        flush()

    # A very small last chunk (e.g. a closing link list) carries little meaning on its
    # own and can win searches just by sharing a keyword, so merge it into the previous one.
    if len(chunks) > 1 and chunks[-1].word_count < min_words:
        last, prev = chunks.pop(), chunks.pop()
        body = prev.text + "\n\n" + last.text
        chunks.append(
            Chunk(
                chunk_id=prev.chunk_id,
                doc_id=prev.doc_id,
                text=body,
                embed_text=f"{doc.title} > {prev.section}\n\n{body}",
                section=prev.section,
                position=prev.position,
                word_count=len(body.split()),
            )
        )
    return chunks


def _emit(doc: Document, chunks: list[Chunk], units: list[_Unit], path: tuple[str, ...]) -> None:
    body = "\n\n".join(u.text for u in units).strip()
    section = " > ".join(path) if path else "Introduction"
    position = len(chunks)
    chunks.append(
        Chunk(
            chunk_id=f"{doc.doc_id}-{position:03d}",
            doc_id=doc.doc_id,
            text=body,
            embed_text=f"{doc.title} > {section}\n\n{body}",
            section=section,
            position=position,
            word_count=len(body.split()),
        )
    )


def _split_units(text: str, max_words: int) -> list[_Unit]:
    """Turn markdown into headings, paragraphs and code blocks with their heading path."""
    units: list[_Unit] = []
    path: list[str] = []
    buf: list[str] = []
    in_code = False

    def push_buffer() -> None:
        block = "\n".join(buf).strip()
        buf.clear()
        if block:
            for piece in _split_large(block, max_words):
                units.append(_Unit(tuple(path), piece, len(piece.split())))

    for line in text.split("\n"):
        if line.strip().startswith("```"):
            if not in_code:
                push_buffer()
            buf.append(line)
            in_code = not in_code
            if not in_code:
                push_buffer()
            continue
        if in_code:
            buf.append(line)
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)", line)
        if heading:
            push_buffer()
            level = len(heading.group(1))
            if level == 1:  # document title; already stored as metadata
                path = []
                continue
            depth = level - 2  # "##" is depth 0
            path = path[:depth] + [heading.group(2).strip()]
            units.append(_Unit(tuple(path), line.strip(), len(line.split()), is_heading=True))
        elif not line.strip():
            push_buffer()
        else:
            buf.append(line)
    push_buffer()
    return units


def _split_large(block: str, max_words: int) -> list[str]:
    """Split a single block larger than a chunk, by lines (code) or words (prose)."""
    if len(block.split()) <= max_words:
        return [block]
    pieces: list[str] = []
    current: list[str] = []
    count = 0
    for line in block.split("\n"):
        n = len(line.split())
        if current and count + n > max_words:
            pieces.append("\n".join(current))
            current, count = [], 0
        if n > max_words:  # one enormous line of prose: split by words
            words = line.split()
            for i in range(0, len(words), max_words):
                pieces.append(" ".join(words[i : i + max_words]))
            continue
        current.append(line)
        count += n
    if current:
        pieces.append("\n".join(current))
    return pieces
