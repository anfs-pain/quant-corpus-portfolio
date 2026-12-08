r"""Chunk Markdown by section, keeping ordinary display math intact.
Length limits are character budgets; oversize blocks may still split.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Display math that must never be split mid-block.
_MATH_BLOCK = re.compile(
    r"(\$\$.*?\$\$"
    r"|\\\[.*?\\\]"
    r"|\\begin\{(?:equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?|split)\}"
    r".*?\\end\{(?:equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?|split)\})",
    re.DOTALL,
)
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$", re.MULTILINE)
_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)

# LaTeX tokenizes far worse than prose (every backslash command costs tokens),
# so the character budget is conservative: ~3.2 chars/token rather than the ~4
# that plain English gives.
TARGET_CHARS = 1300
MAX_CHARS = 1900
OVERLAP_CHARS = 400
# A single math block longer than this is split on its row separators rather
# than silently truncated by the embedder.
HARD_MAX_CHARS = 4000
MIN_CHARS = 120


@dataclass
class Chunk:
    text: str
    section: str
    index: int
    n_chars: int = 0
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.n_chars = len(self.text)


def strip_frontmatter(markdown: str) -> tuple[str, dict[str, str]]:
    """Remove the YAML header the QA gate prepends, returning its fields."""
    match = _FRONTMATTER.match(markdown)
    if not match:
        return markdown, {}
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            value = value[1:-1]
        meta[key.strip()] = value
    return markdown[match.end():], meta


def split_sections(body: str) -> list[tuple[str, str]]:
    """Split markdown into ``(heading, text)`` pairs, in document order."""
    matches = list(_HEADING.finditer(body))
    if not matches:
        return [("", body)]

    sections: list[tuple[str, str]] = []
    preamble = body[: matches[0].start()].strip()
    if preamble:
        sections.append(("", preamble))
    for i, match in enumerate(matches):
        heading = match.group(2).strip()
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        text = body[start:end].strip()
        if text:
            sections.append((heading, text))
    return sections


def atomic_units(text: str) -> list[str]:
    """Break text into pieces that may be recombined but never split.

    Display-math blocks come out whole; everything between them is split on
    paragraph boundaries.
    """
    units: list[str] = []
    position = 0
    for match in _MATH_BLOCK.finditer(text):
        before = text[position : match.start()]
        units.extend(p.strip() for p in re.split(r"\n\s*\n", before) if p.strip())
        units.append(match.group(0).strip())
        position = match.end()
    tail = text[position:]
    units.extend(p.strip() for p in re.split(r"\n\s*\n", tail) if p.strip())
    return units


def _split_oversized(unit: str) -> list[str]:
    """Last resort for a single unit longer than MAX_CHARS.

    A math block is kept whole where it plausibly fits, because a truncated
    equation is worse than a long chunk. But some documents contain a single
    ``align`` environment tens of thousands of characters long (measured: one at
    35,756), and the embedder would silently discard everything past its
    512-token window. Past :data:`HARD_MAX_CHARS` such a block is split on its
    own ``\\\\`` row separators — imperfect, but it beats dropping the tail.
    """
    if len(unit) <= MAX_CHARS:
        return [unit]

    if _MATH_BLOCK.fullmatch(unit):
        if len(unit) <= HARD_MAX_CHARS:
            return [unit]
        rows = re.split(r"(?<=\\\\)\s*\n", unit)
        pieces, current = [], ""
        for row in rows:
            if current and len(current) + len(row) > HARD_MAX_CHARS:
                pieces.append(current.strip())
                current = row
            else:
                current = f"{current}\n{row}".strip()
        if current.strip():
            pieces.append(current.strip())
        # Not every giant environment has `\\` rows to break on — one measured
        # block stayed at 35,554 chars after this pass. Fall back to newlines,
        # then to a hard slice, so nothing reaches the embedder oversized.
        final: list[str] = []
        for piece in pieces or [unit]:
            if len(piece) <= HARD_MAX_CHARS:
                final.append(piece)
                continue
            lines, buf = piece.split("\n"), ""
            for line in lines:
                if buf and len(buf) + len(line) > HARD_MAX_CHARS:
                    final.append(buf.strip())
                    buf = line
                else:
                    buf = f"{buf}\n{line}".strip()
            if buf.strip():
                final.append(buf.strip())
        return [
            part
            for piece in final
            for part in (
                [piece]
                if len(piece) <= HARD_MAX_CHARS
                else [
                    piece[i : i + HARD_MAX_CHARS]
                    for i in range(0, len(piece), HARD_MAX_CHARS)
                ]
            )
        ]

    pieces = []
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+", unit):
        if current and len(current) + len(sentence) + 1 > TARGET_CHARS:
            pieces.append(current.strip())
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current.strip():
        pieces.append(current.strip())
    # A blob with no sentence punctuation (a giant table, a stripped-down
    # equation array that did not match _MATH_BLOCK) survives the loop above
    # whole. Enforce the ceiling unconditionally so nothing reaches the
    # embedder larger than its context can hold.
    return _enforce_max(pieces or [unit])


def _enforce_max(pieces: list[str]) -> list[str]:
    """Hard-slice anything still above :data:`HARD_MAX_CHARS`."""
    out: list[str] = []
    for piece in pieces:
        if len(piece) <= HARD_MAX_CHARS:
            out.append(piece)
            continue
        out.extend(
            piece[i : i + HARD_MAX_CHARS] for i in range(0, len(piece), HARD_MAX_CHARS)
        )
    return out


def chunk_markdown(markdown: str, meta: dict[str, Any] | None = None) -> list[Chunk]:
    """Chunk one document's markdown, structure first and length second."""
    body, front = strip_frontmatter(markdown)
    combined: dict[str, Any] = {**front, **(meta or {})}

    chunks: list[Chunk] = []
    for heading, section_text in split_sections(body):
        units: list[str] = []
        for unit in atomic_units(section_text):
            units.extend(_split_oversized(unit))

        current: list[str] = []
        current_len = 0
        for unit in units:
            unit_len = len(unit)
            # Close the chunk when adding this unit would overshoot, but never
            # emit an empty one just because a single unit is huge.
            if current and current_len + unit_len + 2 > TARGET_CHARS:
                text = "\n\n".join(current)
                if len(text) >= MIN_CHARS:
                    chunks.append(Chunk(text, heading, len(chunks), meta=combined))
                # Overlap carries the last WHOLE unit, never a character slice.
                # Do not carry an equation into the next chunk.
                last = current[-1]
                carry = (
                    [last]
                    if len(last) <= OVERLAP_CHARS and not _MATH_BLOCK.fullmatch(last)
                    else []
                )
                current = [*carry, unit]
                current_len = sum(len(p) + 2 for p in current)
            else:
                current.append(unit)
                current_len += unit_len + 2

        if current:
            text = "\n\n".join(current)
            if len(text) >= MIN_CHARS:
                chunks.append(Chunk(text, heading, len(chunks), meta=combined))

    # Re-number after filtering so indices are contiguous.
    for i, chunk in enumerate(chunks):
        chunk.index = i
    return chunks
