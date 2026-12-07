from ai_answerme.domain.corpus import Chunk
from ai_answerme.retrieval.bm25 import ScoredChunk
from ai_answerme.retrieval.reranker import RerankingRetriever, chunk_document
from ai_answerme.retrieval.retrievers import build_retriever


def _chunk(i, text="word", heading=("Processes",)):
    return Chunk(
        chunk_id=f"c{i}",
        subject_id="operating_systems",
        source_id="os_notes_02",
        pages=[i],
        heading_path=list(heading),
        element_ids=[f"e{i}"],
        text=text,
        token_count=1,
        chunking_config_version="t",
    )


class FakeBase:
    def __init__(self, chunks):
        self.chunks = chunks
        self.calls = []

    def search(self, query, k, subject_id=None):
        self.calls.append(k)
        return [ScoredChunk(c, 1.0, n + 1) for n, c in enumerate(self.chunks[:k])]


class FakeScorer:
    def __init__(self, by_text):
        self.by_text = by_text
        self.seen = []

    def score(self, query, documents):
        self.seen.append((query, list(documents)))
        return [self.by_text.get(d.split("\n", 1)[-1], 0.0) for d in documents]

    def model_info(self):
        return {"model": "fake"}


def test_reranker_reorders_candidates_and_keeps_base_order_on_ties():
    chunks = [_chunk(1, "a"), _chunk(2, "b"), _chunk(3, "c"), _chunk(4, "d")]
    base = FakeBase(chunks)
    scorer = FakeScorer({"c": 0.9, "a": 0.5, "b": 0.5})
    hits = RerankingRetriever(base, scorer, candidates=4).search("q", 2)
    assert [h.chunk.chunk_id for h in hits] == ["c3", "c1"]
    assert [h.rank for h in hits] == [1, 2] and hits[0].score == 0.9
    assert base.calls == [4]  # candidates, not k
    assert scorer.seen[0][1][0] == "Processes\na"  # heading path is shown


def test_chunk_document_without_heading():
    assert chunk_document(_chunk(1, "text", heading=())) == "text"


def test_build_retriever_rerank_over_bm25(tmp_path):
    chunks = [_chunk(1, "process states"), _chunk(2, "memory paging"), _chunk(3, "states")]
    cfg = {
        "type": "rerank",
        "candidates": 3,
        "base": {"type": "bm25", "k1": 1.2, "b": 0.75},
        "reranker": {"model": "fake"},
    }
    retriever, info = build_retriever(
        cfg, chunks, tmp_path, "t", reranker=FakeScorer({"memory paging": 1.0})
    )
    assert info["reranker"] == {"model": "fake"}
    assert retriever.search("process states paging", 1)[0].chunk.chunk_id == "c2"


def test_report_summary_names_reranker_and_base():
    from ai_answerme.evaluation.retrieval_eval import _retriever_summary

    cfg = {
        "type": "rerank",
        "candidates": 30,
        "base": {"type": "bm25", "k1": 1.2, "b": 0.75},
        "reranker": {"model": "Qwen/Qwen3-Reranker-0.6B"},
    }
    text = _retriever_summary(cfg)
    assert "Qwen/Qwen3-Reranker-0.6B" in text and "top 30" in text and "bm25" in text
    assert "rrf" in _retriever_summary({**cfg, "fuse": "rrf"})


def test_rrf_fusion_keeps_strong_base_ranks():
    chunks = [_chunk(i, t) for i, t in enumerate("abcd", start=1)]
    base = FakeBase(chunks)  # base order a, b, c, d
    scorer = FakeScorer({"d": 0.9, "c": 0.8, "b": 0.7, "a": 0.1})  # reranker reverses
    pure = RerankingRetriever(base, scorer, candidates=4).search("q", 4)
    assert [h.chunk.chunk_id for h in pure] == ["c4", "c3", "c2", "c1"]
    fused = RerankingRetriever(base, scorer, candidates=4, fuse="rrf").search("q", 4)
    # a: 1/61 + 1/64, d: 1/64 + 1/61 -> tie broken by chunk_id; b and c also tie
    assert {h.chunk.chunk_id for h in fused[:2]} == {"c1", "c4"}
    assert [h.rank for h in fused] == [1, 2, 3, 4]
