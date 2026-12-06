"""Deterministic, conservative normalisation (ingestion-design.md §4).

Only whitespace is touched. Symbols, code, commands, addresses and notation are never altered.
"""

from __future__ import annotations

import re

from ai_answerme.domain.corpus import Element

_SPACES = re.compile(r"[ \t   ]+")
_MANY_NEWLINES = re.compile(r"\n{3,}")


def normalise_text(text: str) -> str:
    """Unify line breaks, collapse inner runs of spaces, trim line ends, cap blank lines at one.

    Leading indentation is kept (it encodes bullet levels); tabs there become two spaces.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\v", "\n")
    lines = []
    for line in text.split("\n"):
        body = line.lstrip(" \t")
        indent = line[: len(line) - len(body)].replace("\t", "  ")
        lines.append((indent + _SPACES.sub(" ", body)).rstrip() if body else "")
    return _MANY_NEWLINES.sub("\n\n", "\n".join(lines)).strip("\n").rstrip()


def deduplicate_page_elements(elements: list[Element]) -> list[Element]:
    """Drop exact repeats (same page, type and non-empty text); flag the kept element."""
    seen: dict[tuple[int, str, str], Element] = {}
    kept: list[Element] = []
    for el in elements:
        key = (el.page, el.type, el.text)
        if el.text and key in seen:
            first = seen[key]
            if "deduplicated" not in first.flags:
                first.flags.append("deduplicated")
            continue
        seen[key] = el
        kept.append(el)
    return kept
