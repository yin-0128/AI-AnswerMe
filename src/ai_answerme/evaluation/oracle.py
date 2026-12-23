"""Oracle-context diagnostic: answer with the labelled evidence instead of retrieved evidence.

Evaluation only, never used to answer real questions. Supplying the chunks on a record's
labelled relevant pages (most relevant first) shows how good answers could be with perfect
retrieval, which separates retrieval failures from generation (reasoning) failures. The labels
are page locations in the lecture notes, not reference answers, so nothing leaks from the
answer key into the prompt.
"""

from __future__ import annotations

from collections.abc import Sequence

from ai_answerme.domain.corpus import Chunk
from ai_answerme.evaluation.retrieval_metrics import Labels, chunk_relevance
from ai_answerme.retrieval.bm25 import ScoredChunk


class OracleRetriever:
    """Labelled chunks first (relevance 2, then 1, in document order), then ``base`` hits.

    Set ``labels`` before each search (``run_generation_eval`` does this per record).
    """

    def __init__(self, base, chunks: Sequence[Chunk]):
        self.base = base
        self.chunks = list(chunks)
        self.labels: Labels = {}

    def search(self, query: str, k: int, subject_id: str | None = None) -> list[ScoredChunk]:
        gold = [
            (chunk_relevance(c.source_id, c.pages, self.labels), c)
            for c in self.chunks
            if subject_id is None or c.subject_id == subject_id
        ]
        gold = [
            c
            for rel, c in sorted(
                ((rel, c) for rel, c in gold if rel > 0),
                key=lambda x: (-x[0], x[1].source_id, x[1].pages),
            )
        ]
        seen = {c.chunk_id for c in gold}
        rest = [h.chunk for h in self.base.search(query, k, subject_id=subject_id)]
        ordered = gold + [c for c in rest if c.chunk_id not in seen]
        return [ScoredChunk(c, 1.0 / (n + 1), n + 1) for n, c in enumerate(ordered[:k])]


def _parts(answerer) -> list:
    """The answerer itself, or the answerer of each route of a routed one."""
    routes = getattr(answerer, "answerers", None)
    return list(routes.values()) if routes else [answerer]


def use_oracle(answerer, chunks: Sequence[Chunk]) -> OracleRetriever:
    """Give ``answerer`` one oracle retriever, shared by all routes if it is routed."""
    parts = _parts(answerer)
    oracle = OracleRetriever(parts[0].retriever, chunks)
    for part in parts:
        part.retriever = oracle
    return oracle


def oracle_of(answerer) -> OracleRetriever | None:
    """The oracle retriever in use, or None for a normal run."""
    retriever = getattr(_parts(answerer)[0], "retriever", None)
    return retriever if isinstance(retriever, OracleRetriever) else None
