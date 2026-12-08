"""Numeric check for worked answers (accuracy strategy S1.3).

Finds the numbers in a record's key points (results, intermediate values, addresses) and
checks whether the generated answer contains them. It is a cross-check that helps a reviewer
score calculations quickly; it is not a score on its own, because an answer can contain the
right numbers with wrong reasoning, or state a correct result in another form (2 KB vs 2048).

Matching:
- dotted values such as IP addresses (155.1.152.0) must match exactly;
- thousands separators are ignored (11,142.17 = 11142.17);
- other numbers match within a relative tolerance (default 0.1%), so a rounding difference
  such as 11,143.12 for 11,142.17 still counts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# 155.1.152.0 | 11,142.17 | 2^22 is read as 2 and 22 | -20,056.47 keeps its digits only
_NUMBER = re.compile(r"\d+(?:\.\d+){2,}|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


@dataclass(frozen=True)
class NumericCheck:
    expected: list[str]  # distinct numbers in the key points, in order
    found: list[str]
    missing: list[str]

    @property
    def coverage(self) -> float | None:
        return len(self.found) / len(self.expected) if self.expected else None


def numbers(text: str) -> list[str]:
    """Distinct numbers in ``text`` in order of first appearance, separators removed."""
    out: list[str] = []
    for match in _NUMBER.finditer(text or ""):
        value = match.group().replace(",", "")
        if value not in out:
            out.append(value)
    return out


def _same(expected: str, candidate: str, tolerance: float) -> bool:
    if expected.count(".") > 1 or candidate.count(".") > 1:
        return expected == candidate
    a, b = float(expected), float(candidate)
    if a == b:
        return True
    return a != 0 and abs(a - b) / abs(a) <= tolerance


def check(key_points: list[str], answer: str, tolerance: float = 0.001) -> NumericCheck:
    expected = numbers(" ".join(key_points))
    in_answer = numbers(answer)
    found = [e for e in expected if any(_same(e, c, tolerance) for c in in_answer)]
    return NumericCheck(expected, found, [e for e in expected if e not in found])
