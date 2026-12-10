"""Query rewriting for search: the model turns the exam question into a short line of search
terms in lecture-note vocabulary, and that line is searched **separately** and fused with the
original query by Reciprocal Rank Fusion (retrieval-design.md §5f).

Why: on TCP/IP the remaining misses need words that are not in the question at all ("EUI-64"
for an "Auto Config address", ``ip route`` for "default routes"), and no reordering of the
question's own text helped (§5e).

How this differs from the earlier HyDE-style ``expand-0.1`` (generation/query_expansion.py,
no gain on 17 records): terms rather than an invented passage, and fusion rather than
appending, so a wrong rewrite adds candidates but cannot replace the original ranking.

The rewrite is used **only to search**. It is never shown to the answer model, cited or
returned as evidence. The prompt contains only the student's question: no reference answers.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from ai_answerme.generation.llm import Generator
from ai_answerme.retrieval.bm25 import ScoredChunk

REWRITE_PROMPTS = {
    "rewrite-0.1": """You write search queries for a university course's lecture slides. \
The input is an exam question; any text before the final question is its scenario. Write \
ONE line of 5 to 15 search terms naming the course concepts, methods, rules, protocols, \
commands or formulas needed to answer the final question. Use standard textbook terms and \
common alternative names (for example "EUI-64 interface ID", "default route ip route", \
"last usable IP address"). Leave out the scenario's own names, numbers and addresses. Do not \
answer the question. Output only the search terms.""",
    # 0.2: rewrite-0.1 often listed 15-25 generic terms ("process scheduling, CPU utilization,
    # ...") that pulled in neighbouring Operating Systems slides (§5f). Ask for the one method
    # or concept being asked about, a few exact names, and no generic words. Its examples come
    # from outside the three courses: rewrite-0.1's examples were taken from the development
    # misses it was then scored on.
    "rewrite-0.2": """You write search queries for a university course's lecture slides. \
The input is an exam question; any text before the final question is its scenario. Name the \
ONE specific concept, method, rule, protocol or command that the final question asks about, \
plus its common alternative names: at most 6 terms, separated by commas (for example \
"binary search, half-interval search" or "photosynthesis, light reactions, Calvin cycle"). Do not \
add general words such as "process", "system", "calculation", "example" or "diagram". Leave \
out the scenario's own names, numbers and addresses. Do not answer the question. Output only \
the terms.""",
}

_LABEL = re.compile(r"^\s*(search\s+(terms|query)|query|terms)\s*:\s*", re.IGNORECASE)


def clean_rewrite(text: str) -> str:
    """First non-empty line, without a reasoning block, markdown or a leading label."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    text = re.sub(r"[*#`]+", "", text)
    for line in text.splitlines():
        line = _LABEL.sub("", line.strip()).strip()
        if line:
            return line
    return ""


class LLMQueryRewriter:
    """Callable: question -> search terms (one line, possibly empty)."""

    def __init__(self, generator: Generator, version: str, max_terms: int | None = None):
        if version not in REWRITE_PROMPTS:
            raise ValueError(f"unknown query rewrite prompt: {version}")
        self.generator = generator
        self.version = version
        self.max_terms = max_terms  # keep only the first N comma/semicolon-separated terms

    def __call__(self, question: str) -> str:
        messages = [
            {"role": "system", "content": REWRITE_PROMPTS[self.version]},
            {"role": "user", "content": f"Exam question:\n{question.strip()}"},
        ]
        terms = clean_rewrite(self.generator.generate(messages).text)
        if self.max_terms:
            parts = [t.strip() for t in re.split(r"[,;]", terms) if t.strip()]
            terms = ", ".join(parts[: self.max_terms])
        return terms


class RewriteFusionRetriever:
    """RRF of ``base`` searched with the original query and with its rewrite.

    ``last_rewrite`` holds the rewrite of the latest search, for reports and diagnostics.
    An empty rewrite falls back to the original ranking."""

    def __init__(
        self,
        base,
        rewrite: Callable[[str], str],
        candidates: int = 60,
        rrf_k: int = 60,
    ):
        self.base = base
        self.rewrite = rewrite
        self.candidates = candidates
        self.rrf_k = rrf_k
        self.last_rewrite: str | None = None

    def search(self, query: str, k: int, subject_id: str | None = None) -> list[ScoredChunk]:
        from ai_answerme.retrieval.retrievers import reciprocal_rank_fusion

        terms = self.rewrite(query)
        self.last_rewrite = terms
        if not terms:
            return self.base.search(query, k, subject_id=subject_id)
        depth = max(k, self.candidates)
        rankings = [
            self.base.search(query, depth, subject_id=subject_id),
            self.base.search(terms, depth, subject_id=subject_id),
        ]
        return reciprocal_rank_fusion(rankings, k, self.rrf_k)
