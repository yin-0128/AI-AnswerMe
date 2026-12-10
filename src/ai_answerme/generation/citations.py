"""Citation parsing and the insufficient-evidence check for model output."""

from __future__ import annotations

import re
from collections.abc import Collection

from ai_answerme.generation.prompts import COVERAGE_PREFIX, COVERAGE_VALUES, INSUFFICIENT_MARKER

# [S1]  [S1, S3]  [S1; S3]  [S1][S2]
_GROUP = re.compile(r"\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]", re.IGNORECASE)
_LABEL = re.compile(r"S\d+", re.IGNORECASE)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def strip_reasoning(text: str) -> str:
    """Remove a <think>...</think> block if the runtime returned one inline."""
    return _THINK.sub("", text).strip()


def parse_citations(text: str, valid: Collection[str]) -> tuple[list[str], list[str]]:
    """(valid labels cited, invalid labels cited), each in order of first use."""
    cited, invalid = [], []
    for group in _GROUP.finditer(text):
        for raw in _LABEL.findall(group.group(1)):
            label = raw.upper()
            target = cited if label in valid else invalid
            if label not in target:
                target.append(label)
    return cited, invalid


def evidence_coverage(text: str) -> str | None:
    """The value of the last "Evidence coverage: <value>" line (prompt answer-0.3+), if any."""
    prefix = COVERAGE_PREFIX.lower()
    for line in reversed(text.splitlines()):
        cleaned = line.strip().strip("*_#>` ").lower()
        if cleaned.startswith(prefix):
            value = cleaned[len(prefix) :].strip(" *_.:`").split()
            return value[0] if value and value[0] in COVERAGE_VALUES else None
    return None


def is_insufficient(text: str) -> bool:
    """Abstained: a marker line with no citation above it, or a final coverage of "none".

    Usually the marker is the first line. The model sometimes first says, without citing
    anything, that the excerpts lack the topic and writes the marker on a later line
    (abstention probes, 2026-12-10). A marker after cited content is a partial answer that
    names the missing part, so it still counts as an answer."""
    for line in text.splitlines():
        if line.strip().strip("*#_ :").upper().startswith(INSUFFICIENT_MARKER):
            return True
        if _GROUP.search(line):
            break
    return evidence_coverage(text) == "none"
