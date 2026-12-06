"""Speaker-notes relevance filter (ingestion-design.md §5, owner decision 2026-12-06).

Conservative by design: a note is dropped only when nothing substantive remains after
setting aside clearly logistical lines (source tags, animation/click instructions, links,
"see following slides"). Kept notes are stored unmodified. Every dropped note is reported.
"""

from __future__ import annotations

import re

MIN_CONTENT_CHARS = 40
MIN_CONTENT_WORDS = 6

LOGISTICS_PATTERNS: dict[str, re.Pattern[str]] = {
    "source_tag": re.compile(r"^(source\s*:.*|ast)$", re.IGNORECASE),
    "animation": re.compile(r"\banimation\b|\bon[- ]click\b|\bclick (to|on)\b", re.IGNORECASE),
    "media_link": re.compile(r"movie icon|https?://", re.IGNORECASE),
    "slide_reference": re.compile(
        r"^(discussed|covered|explained) (on|in) (the )?(following|next) slides?\.?$",
        re.IGNORECASE,
    ),
    "display_or_textbook_pointer": re.compile(
        r"difficult to read|refer to .*\btextbook\b", re.IGNORECASE
    ),
}


def classify_note(text: str) -> tuple[bool, str]:
    """Return (keep, reason). ``reason`` explains drops and names logistics lines set aside."""
    stripped = text.strip()
    if not stripped:
        return False, "empty"
    content_lines: list[str] = []
    matched: set[str] = set()
    for line in (ln.strip() for ln in stripped.splitlines()):
        if not line:
            continue
        hits = [name for name, rx in LOGISTICS_PATTERNS.items() if rx.search(line)]
        if hits:
            matched.update(hits)
        else:
            content_lines.append(line)
    content = " ".join(content_lines)
    if len(content) >= MIN_CONTENT_CHARS and len(content.split()) >= MIN_CONTENT_WORDS:
        return True, ("kept; logistics lines: " + ", ".join(sorted(matched))) if matched else "kept"
    if matched:
        return False, "only logistics: " + ", ".join(sorted(matched))
    return False, f"too short to be substantive ({len(content)} chars)"
