"""Dense/hybrid retrieval with a deterministic fake embedder (no Ollama needed in tests)."""

import hashlib

import numpy as np
import pytest

from ai_answerme.retrieval.bm25 import ScoredChunk, tokenize
from ai_answerme.retrieval.chunking import chunk_corpus
from ai_answerme.retrieval.embeddings import (
    EmbeddingError,
    OllamaEmbedder,
    embed_with_cache,
    format_query,
    l2_normalise,
)
from ai_answerme.retrieval.retrievers import (
    DenseIndex,
    HybridRetriever,
    build_retriever,
    reciprocal_rank_fusion,
)

from .test_retrieval import CHUNKING, CONFIG, NET_DOC, OS_DOC, workspace  # noqa: F401

DIM = 64


class FakeEmbedder:
    """Hashed bag of words: texts sharing words get similar vectors. Counts calls."""

    model = "fake-embed"

    def __init__(self):
        self.embedded: list[str] = []

    def embed(self, texts):
        self.embedded.extend(texts)
        out = np.zeros((len(texts), DIM), dtype=np.float32)
        for row, text in enumerate(texts):
            body = text.split("\nQuery: ", 1)[-1]  # ignore the instruction prefix
            for tok in tokenize(body):
                out[row, int(hashlib.md5(tok.encode()).hexdigest(), 16) % DIM] += 1.0
        return l2_normalise(out)


def _chunks():
    return chunk_corpus([OS_DOC, NET_DOC], CHUNKING)


def test_format_query_adds_instruction_only_when_given():
    assert format_query("q", "Find slides") == "Instruct: Find slides\nQuery: q"
    assert format_query("q", None) == "q"


def test_dense_index_ranks_and_filters_subject():
    chunks = _chunks()
    emb = FakeEmbedder()
    index = DenseIndex(chunks, emb.embed([c.text for c in chunks]), emb, "Find slides")
    hits = index.search("blocked process waits for keyboard input event", 2, "operating_systems")
    assert hits[0].chunk.pages == [2] and [h.rank for h in hits] == [1, 2]
    assert all(h.chunk.subject_id == "operating_systems" for h in hits)
    assert emb.embedded[-1].startswith("Instruct: Find slides\nQuery: ")


def test_dense_index_requires_one_vector_per_chunk():
    with pytest.raises(ValueError):
        DenseIndex(_chunks(), np.zeros((1, DIM), np.float32), FakeEmbedder())


def test_embedding_cache_reuses_vectors_and_embeds_only_changes(tmp_path):
    path = tmp_path / "fake-embed/c1.npz"
    emb = FakeEmbedder()
    v1, fresh1 = embed_with_cache(["alpha beta", "gamma", "alpha beta"], emb, path)
    assert fresh1 == 2 and v1.shape == (3, DIM) and np.allclose(v1[0], v1[2])
    emb2 = FakeEmbedder()
    v2, fresh2 = embed_with_cache(["alpha beta", "gamma", "delta"], emb2, path)
    assert fresh2 == 1 and emb2.embedded == ["delta"]
    assert np.allclose(v1[1], v2[1])


def test_embedding_cache_ignored_for_other_model(tmp_path):
    path = tmp_path / "c1.npz"
    embed_with_cache(["alpha"], FakeEmbedder(), path)
    other = FakeEmbedder()
    other.model = "another-model"
    _, fresh = embed_with_cache(["alpha"], other, path)
    assert fresh == 1


def _hit(chunk, rank):
    return ScoredChunk(chunk, 0.0, rank)


def test_rrf_hand_computed():
    a, b, c = _chunks()[:3]
    fused = reciprocal_rank_fusion(
        [[_hit(a, 1), _hit(b, 2)], [_hit(b, 1), _hit(c, 2)]], k=3, rrf_k=60
    )
    assert [h.chunk.chunk_id for h in fused][0] == b.chunk_id  # 1/62 + 1/61 beats 1/61
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61, abs=1e-6)
    assert [h.rank for h in fused] == [1, 2, 3]


def test_build_hybrid_from_config(tmp_path):
    cfg = {
        "type": "hybrid",
        "candidates": 5,
        "rrf_k": 60,
        "components": [
            {"type": "bm25", "k1": 1.2, "b": 0.75},
            {"type": "dense", "embedder": {"runtime": "ollama", "model": "fake-embed"}},
        ],
    }
    retriever, info = build_retriever(cfg, _chunks(), tmp_path, "c1", FakeEmbedder())
    assert isinstance(retriever, HybridRetriever)
    assert info["component_1_dense"]["embedded_now"] == len(_chunks())
    hits = retriever.search("keyboard input", 3, "operating_systems")
    assert hits[0].chunk.pages == [2]
    with pytest.raises(ValueError):
        build_retriever({"type": "magic"}, _chunks(), tmp_path, "c1")


def test_ollama_unreachable_gives_clear_error():
    emb = OllamaEmbedder("m", base_url="http://127.0.0.1:9", timeout=2)
    with pytest.raises(EmbeddingError, match="ollama serve"):
        emb.embed(["x"])


def test_runner_with_dense_retriever(workspace):  # noqa: F811
    from ai_answerme.evaluation.retrieval_eval import run_retrieval_eval

    cfg = {
        **CONFIG,
        "config_version": "r-dense",
        "retriever": {"type": "dense", "embedder": {"runtime": "ollama", "model": "fake-embed"}},
    }
    result = run_retrieval_eval(cfg, workspace, embedder=FakeEmbedder())
    assert result["records"] == 2
    assert result["retriever_info"]["embedded_now"] > 0
    assert (workspace.processed_root.parent / "indexes/embeddings/fake-embed/c1.npz").is_file()


def test_ollama_embedder_sends_options_only_when_given(monkeypatch):
    sent = []

    def fake_post(self, path, payload):
        sent.append(payload)
        return {"embeddings": [[1.0, 0.0]] * len(payload["input"])}

    monkeypatch.setattr(OllamaEmbedder, "_post", fake_post)
    OllamaEmbedder("m").embed(["a"])
    OllamaEmbedder("m", options={"num_gpu": 0}).embed(["a"])
    assert "options" not in sent[0]
    assert sent[1]["options"] == {"num_gpu": 0}


def test_query_options_apply_to_queries_not_documents(monkeypatch, tmp_path):
    calls = []

    def fake_post(self, path, payload):
        calls.append((payload["input"], payload.get("options")))
        return {"embeddings": [[1.0, 0.0]] * len(payload["input"])}

    monkeypatch.setattr(OllamaEmbedder, "_post", fake_post)
    monkeypatch.setattr(OllamaEmbedder, "model_info", lambda self: {"model": self.model})
    cfg = {
        "type": "dense",
        "embedder": {"runtime": "ollama", "model": "m", "query_options": {"num_gpu": 0}},
    }
    retriever, info = build_retriever(cfg, _chunks(), tmp_path, "c1")
    assert all(options is None for _, options in calls)  # chunk embedding: default device
    calls.clear()
    retriever.search("a question", k=1)
    assert calls == [([calls[0][0][0]], {"num_gpu": 0})]
    assert info["query_options"] == {"num_gpu": 0}


def test_cache_keeps_vectors_of_other_text_sets(tmp_path):
    """Plain and enriched chunk texts share one cache file; saving one set must not drop the
    other (found when an RRF of both re-embedded everything on every build)."""
    path = tmp_path / "cache.npz"
    emb = FakeEmbedder()
    embed_with_cache(["alpha text", "beta text"], emb, path)
    embed_with_cache(["context\nalpha text"], emb, path)
    emb.embedded.clear()
    _, fresh = embed_with_cache(["alpha text", "beta text"], emb, path)
    assert fresh == 0 and emb.embedded == []


def test_weighted_rrf_scales_each_ranking():
    a, b = _chunks()[:2]
    rankings = [[_hit(a, 1), _hit(b, 2)], [_hit(b, 1), _hit(a, 2)]]
    # equal weights: a tie, broken by chunk ID; dense weighted 1, BM25 0.5: the first wins
    fused = reciprocal_rank_fusion(rankings, k=2, rrf_k=60, weights=[1.0, 0.5])
    assert fused[0].chunk.chunk_id == a.chunk_id
    assert fused[0].score == pytest.approx(1 / 61 + 0.5 / 62, abs=1e-6)
    unweighted = reciprocal_rank_fusion(rankings, k=2, rrf_k=60)
    assert unweighted[0].score == pytest.approx(1 / 61 + 1 / 62, abs=1e-6)
    with pytest.raises(ValueError, match="weights"):
        reciprocal_rank_fusion(rankings, k=2, weights=[1.0])


def test_hybrid_config_component_weights(tmp_path):
    cfg = {
        "type": "hybrid",
        "candidates": 5,
        "components": [
            {"type": "bm25", "k1": 1.2, "b": 0.75, "weight": 0.5},
            {"type": "dense", "embedder": {"runtime": "ollama", "model": "fake-embed"}},
        ],
    }
    retriever, info = build_retriever(cfg, _chunks(), tmp_path, "c1", FakeEmbedder())
    assert retriever.weights == [0.5, 1.0]
    assert info["weights"] == [0.5, 1.0]
