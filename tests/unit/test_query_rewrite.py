"""Query rewriting fused with the original query (retrieval-design.md §5f). No Ollama needed."""

import pytest

from ai_answerme.generation.llm import GenerationResult
from ai_answerme.retrieval.bm25 import ScoredChunk
from ai_answerme.retrieval.query_rewrite import (
    REWRITE_PROMPTS,
    LLMQueryRewriter,
    RewriteFusionRetriever,
    clean_rewrite,
)
from ai_answerme.retrieval.retrievers import build_retriever

from .test_dense_retrieval import FakeEmbedder, _chunks


class FakeGenerator:
    def __init__(self, text):
        self.text = text
        self.messages = []

    def generate(self, messages):
        self.messages.append(messages)
        return GenerationResult(text=self.text, stats={}, tool_calls=[])

    def model_info(self):
        return {"name": "fake"}


class ListRetriever:
    """Returns a fixed ranking per query text; records the queries it was asked."""

    def __init__(self, chunks, rankings):
        self.chunks = {c.chunk_id: c for c in chunks}
        self.rankings = rankings
        self.queries = []

    def search(self, query, k, subject_id=None):
        self.queries.append((query, k, subject_id))
        ids = self.rankings[query][:k]
        return [ScoredChunk(self.chunks[c], 1.0, r) for r, c in enumerate(ids, start=1)]


def test_clean_rewrite_strips_reasoning_markup_and_extra_lines():
    raw = "<think>hmm</think>\n**Search terms:** EUI-64, interface ID, `ipv6 address`\nextra"
    assert clean_rewrite(raw) == "EUI-64, interface ID, ipv6 address"
    assert clean_rewrite("  \n\n") == ""


def test_rewriter_sends_question_and_returns_clean_terms():
    gen = FakeGenerator("Search terms: default route, ip route 0.0.0.0")
    rewrite = LLMQueryRewriter(gen, "rewrite-0.1")
    assert rewrite("Show the default IP routes of R1.") == "default route, ip route 0.0.0.0"
    system, user = gen.messages[0]
    assert system["content"] == REWRITE_PROMPTS["rewrite-0.1"]
    assert "Show the default IP routes of R1." in user["content"]


def test_rewriter_rejects_unknown_version():
    with pytest.raises(ValueError):
        LLMQueryRewriter(FakeGenerator("x"), "rewrite-9")


def test_fusion_combines_both_rankings_and_keeps_subject_filter():
    chunks = _chunks()
    a, b, c = (ch.chunk_id for ch in chunks[:3])
    base = ListRetriever(chunks, {"question": [a, b], "terms": [c, b]})
    retriever = RewriteFusionRetriever(base, lambda q: "terms", candidates=10)
    hits = retriever.search("question", 3, subject_id="s1")
    assert [h.chunk.chunk_id for h in hits][0] == b  # in both rankings
    assert {h.chunk.chunk_id for h in hits} == {a, b, c}
    assert base.queries == [("question", 10, "s1"), ("terms", 10, "s1")]
    assert retriever.last_rewrite == "terms"


def test_empty_rewrite_falls_back_to_original_ranking():
    chunks = _chunks()
    a, b = (ch.chunk_id for ch in chunks[:2])
    base = ListRetriever(chunks, {"question": [a, b]})
    retriever = RewriteFusionRetriever(base, lambda q: "", candidates=10)
    hits = retriever.search("question", 2)
    assert [h.chunk.chunk_id for h in hits] == [a, b]
    assert base.queries == [("question", 2, None)]


def test_build_retriever_wraps_base_with_rewrite(tmp_path):
    cfg = {
        "type": "rewrite",
        "base": {
            "type": "dense",
            "embedder": {"runtime": "ollama", "model": "fake-embed"},
        },
        "rewriter": {"prompt_version": "rewrite-0.1", "model": "qwen3:8b"},
        "candidates": 20,
    }
    retriever, info = build_retriever(
        cfg,
        _chunks(),
        tmp_path / "emb",
        "chunk-test",
        FakeEmbedder(),
        query_rewriter=lambda q: "blocked process",
    )
    assert isinstance(retriever, RewriteFusionRetriever)
    assert info["rewriter"]["prompt_version"] == "rewrite-0.1"
    assert retriever.search("keyboard input", 2, "operating_systems")


def test_report_summary_names_the_rewrite():
    from ai_answerme.evaluation.retrieval_eval import _retriever_summary

    cfg = {
        "type": "rewrite",
        "base": {"type": "dense", "embedder": {"model": "e"}},
        "rewriter": {"prompt_version": "rewrite-0.1", "model": "m"},
    }
    assert "rewrite-0.1" in _retriever_summary(cfg)
    assert "dense e" in _retriever_summary(cfg)


def test_max_terms_keeps_only_the_first_terms():
    gen = FakeGenerator("round robin, time quantum, CPU burst, turnaround time, ready queue")
    rewrite = LLMQueryRewriter(gen, "rewrite-0.2", max_terms=3)
    assert rewrite("q") == "round robin, time quantum, CPU burst"


def test_max_terms_also_splits_on_semicolons():
    gen = FakeGenerator("EUI-64; interface ID; link-local")
    assert LLMQueryRewriter(gen, "rewrite-0.2", max_terms=2)("q") == "EUI-64, interface ID"
