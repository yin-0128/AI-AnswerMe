"""Blind calibration of answer scores against a human reviewer (evaluation-framework.md §4).

Claude's scores (answer_scores.py, codes C/P/W/X) are a reading, not ground truth. To check
them, a sample of answers is scored again by the owner without seeing Claude's codes, and
the two sets are compared. The same check later calibrates any automatic judge.

- ``stratified_sample``: a fixed number of items per code, repeatable from a seed, shuffled
  so the order reveals nothing.
- ``agreement``: exact agreement, agreement on the score value (C = 1, P = 0.5, W/X = 0),
  Cohen's kappa and a confusion table (rows = reference rater, columns = other rater).
"""

from __future__ import annotations

import random
from collections import Counter

CODES = ("C", "P", "W", "X")
VALUE = {"C": 1.0, "P": 0.5, "W": 0.0, "X": 0.0}


class CalibrationError(ValueError):
    pass


def stratified_sample(items: list[dict], quota: dict[str, int], seed: int) -> list[dict]:
    """``items`` have a unique ``key`` and Claude's ``code``; returns ``quota[code]`` items
    per code. The result depends only on the item keys, the quota and the seed."""
    rng = random.Random(seed)
    chosen: list[dict] = []
    for code in sorted(quota):
        pool = sorted((i for i in items if i["code"] == code), key=lambda i: i["key"])
        if len(pool) < quota[code]:
            raise CalibrationError(f"quota {quota[code]} for {code} but only {len(pool)} items")
        chosen += rng.sample(pool, quota[code])
    rng.shuffle(chosen)
    return chosen


def _kappa(pairs: list[tuple[str, str]]) -> float | None:
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(first[c] * second[c] for c in CODES) / (n * n)
    if expected == 1:
        return None  # both raters used a single, identical code: kappa is undefined
    return (observed - expected) / (1 - expected)


def agreement(pairs: list[tuple[str, str]]) -> dict:
    """``pairs`` = (reference rater's code, other rater's code) per item."""
    if not pairs:
        raise CalibrationError("no pairs to compare")
    bad = sorted({c for pair in pairs for c in pair if c not in CODES})
    if bad:
        raise CalibrationError(f"unknown code(s) {bad}; use {'/'.join(CODES)}")
    n = len(pairs)
    confusion = {a: {b: 0 for b in CODES} for a in CODES}
    for a, b in pairs:
        confusion[a][b] += 1
    return {
        "n": n,
        "exact": sum(a == b for a, b in pairs) / n,
        "same_value": sum(VALUE[a] == VALUE[b] for a, b in pairs) / n,
        "kappa": _kappa(pairs),
        "confusion": confusion,
    }
