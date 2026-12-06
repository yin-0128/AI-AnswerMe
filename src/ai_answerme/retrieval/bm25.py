"""Okapi BM25 lexical retrieval (baseline, docs/design/retrieval-design.md).

Implemented here (~50 lines) instead of adding a dependency. The tokenizer keeps technical
tokens intact: IP addresses and CIDR (``192.168.1.0/24``), dotted or hyphenated terms
(``802.11``, ``round-robin``) are single tokens, and also emit their parts so that
``round robin`` still matches. No stemming and
no stop-word list in the baseline: both are separate, measured experiments.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from ai_answerme.domain.corpus import Chunk

_TOKEN = re.compile(r"[a-z0-9]+(?:[./\-][a-z0-9]+)*")
_PARTS = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for tok in _TOKEN.findall(text.lower()):
        tokens.append(tok)
        parts = _PARTS.findall(tok)
        if len(parts) > 1:
            tokens.extend(parts)
    return tokens


@dataclass(frozen=True)
class ScoredChunk:
    chunk: Chunk
    score: float
    rank: int


class BM25Index:
    def __init__(self, chunks: list[Chunk], k1: float = 1.2, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self._tf = [Counter(tokenize(c.text)) for c in chunks]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg = (sum(self._len) / len(self._len)) if self._len else 0.0
        df: Counter[str] = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = len(chunks)
        # Lucene's non-negative IDF: log(1 + (N - df + 0.5) / (df + 0.5))
        self._idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def search(self, query: str, k: int, subject_id: str | None = None) -> list[ScoredChunk]:
        terms = [t for t in tokenize(query) if t in self._idf]
        scored: list[tuple[float, int]] = []
        for i, (chunk, tf) in enumerate(zip(self.chunks, self._tf, strict=True)):
            if subject_id is not None and chunk.subject_id != subject_id:
                continue
            norm = self.k1 * (1 - self.b + self.b * self._len[i] / self._avg) if self._avg else 0
            score = 0.0
            for t in terms:
                f = tf.get(t, 0)
                if f:
                    score += self._idf[t] * f * (self.k1 + 1) / (f + norm)
            if score > 0:
                scored.append((score, i))
        # Deterministic: ties broken by chunk_id.
        scored.sort(key=lambda s: (-s[0], self.chunks[s[1]].chunk_id))
        return [
            ScoredChunk(self.chunks[i], round(score, 6), rank)
            for rank, (score, i) in enumerate(scored[:k], start=1)
        ]
