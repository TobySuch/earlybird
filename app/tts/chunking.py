"""Split a script into pieces small enough for a single TTS request."""

from __future__ import annotations

import re

# OpenAI's per-request limit. Also used for ElevenLabs, whose limits vary by model.
MAX_CHARS = 4096

# A markdown heading, or a whole line in bold, starts a new section.
_HEADING = r"(?:#{1,6}[ \t]|\*\*[^\n]+\*\*[ \t]*(?:\n|$))"

# Boundaries from most to least natural, each with the text that rejoins the pieces.
_BOUNDARIES: list[tuple[str, str]] = [
    (rf"\n\s*(?={_HEADING})", "\n\n"),  # sections
    (r"\n[ \t]*\n\s*", "\n\n"),  # paragraphs
    (r"\n", "\n"),  # lines
    (r"(?<=[.!?…])\s+", " "),  # sentences
    (r"\s+", " "),  # words
]


def _is_heading(block: str) -> bool:
    return "\n" not in block and re.match(_HEADING, block) is not None


def _split(text: str, limit: int, level: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    if level == len(_BOUNDARIES):
        return [text[i : i + limit] for i in range(0, len(text), limit)]

    pattern, joiner = _BOUNDARIES[level]
    units: list[str] = []
    for part in re.split(pattern, text):
        part = part.strip()
        if not part:
            continue
        # Keep a heading with what follows, so a chunk never ends on one.
        if units and _is_heading(units[-1]):
            units[-1] += joiner + part
        else:
            units.append(part)

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}{joiner}{unit}" if current else unit
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            chunks.append(current)
        # A unit that is too long on its own is split at the next boundary down.
        *full, current = _split(unit, limit, level + 1)
        chunks.extend(full)
    if current:
        chunks.append(current)
    return chunks


def split_text(text: str, limit: int = MAX_CHARS) -> list[str]:
    """Split text into chunks of at most `limit` characters.

    Whole sections are kept together where they fit, then paragraphs, lines,
    sentences and words.
    """
    return _split(text.strip(), limit, 0)
