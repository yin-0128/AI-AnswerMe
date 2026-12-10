"""Dense, hybrid and reranking retrievers, and a factory from configuration (retrieval-design.md).

All retrievers share ``search(query, k, subject_id) -> list[ScoredChunk]`` so the evaluation
runner can compare them on identical inputs.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ai_answerme.domain.corpus import Chunk
from ai_answerme.retrieval.bm25 import BM25Index, ScoredChunk
from ai_answerme.retrieval.embeddings import (
    Embedder,
    OllamaEmbedder,
    cache_path,
    embed_with_cache,
    format_query,
)
from ai_answerme.retrieval.enrichment import (
    ContextStore,
    EnrichmentError,
    enriched_texts,
    store_path,
)
from ai_answerme.retrieval.reranker import (
    DEFAULT_INSTRUCTION,
    PairScorer,
    Qwen3Reranker,
    RerankingRetriever,
)


class DenseIndex:
    def __init__(
        self,
        chunks: list[Chunk],
        vectors: np.ndarray,
        embedder: Embedder,
        query_instruction: str | None = None,
    ):
        if len(chunks) != len(vectors):
            raise ValueError("one vector per chunk is required")
        self.chunks = chunks
        self.vectors = vectors
        self.embedder = embedder
        self.query_instruction = query_instruction
        self._subject = np.array([c.subject_id for c in chunks])

    def search(self, query: str, k: int, subject_id: str | None = None) -> list[ScoredChunk]:
        q = self.embedder.embed([format_query(query, self.query_instruction)])[0]
        scores = self.vectors @ q
        candidates = np.arange(len(self.chunks))
        if subject_id is not None:
            candidates = candidates[self._subject == subject_id]
        # Deterministic: ties broken by chunk_id.
        order = sorted(
            candidates.tolist(), key=lambda i: (-float(scores[i]), self.chunks[i].chunk_id)
        )
        return [
            ScoredChunk(self.chunks[i], round(float(scores[i]), 6), rank)
            for rank, i in enumerate(order[:k], start=1)
        ]


def reciprocal_rank_fusion(
    rankings: list[list[ScoredChunk]], k: int, rrf_k: int = 60
) -> list[ScoredChunk]:
    """RRF: score = sum over rankings of 1 / (rrf_k + rank)."""
    scores: dict[str, float] = {}
    chunks: dict[str, Chunk] = {}
    for ranking in rankings:
        for hit in ranking:
            cid = hit.chunk.chunk_id
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (rrf_k + hit.rank)
            chunks[cid] = hit.chunk
    order = sorted(scores, key=lambda cid: (-scores[cid], cid))
    return [
        ScoredChunk(chunks[cid], round(scores[cid], 6), rank)
        for rank, cid in enumerate(order[:k], start=1)
    ]


class HybridRetriever:
    def __init__(self, components: list, candidates: int, rrf_k: int = 60):
        self.components = components
        self.candidates = candidates
        self.rrf_k = rrf_k

    def search(self, query: str, k: int, subject_id: str | None = None) -> list[ScoredChunk]:
        depth = max(k, self.candidates)
        rankings = [c.search(query, depth, subject_id=subject_id) for c in self.components]
        return reciprocal_rank_fusion(rankings, k, self.rrf_k)


def build_retriever(
    cfg: dict,
    chunks: list[Chunk],
    cache_root: Path,
    chunking_version: str,
    embedder: Embedder | None = None,
    reranker: PairScorer | None = None,
    enrichment_root: Path | None = None,
    query_rewriter=None,
):
    """Returns (retriever, info) where info records model versions and embedding work.
    ``embedder``/``reranker``/``query_rewriter`` overrides are for tests. ``enrichment_root``
    holds the context sentences of a dense config with an ``enrichment`` block (enrichment.py)."""
    kind = cfg["type"]
    if kind == "bm25":
        return BM25Index(chunks, k1=cfg["k1"], b=cfg["b"]), {}
    if kind == "dense":
        emb_cfg = cfg["embedder"]
        if emb_cfg["runtime"] != "ollama":
            raise ValueError(f"unknown embedding runtime: {emb_cfg['runtime']}")
        info: dict = {}
        query_embedder = embedder
        if embedder is None:
            base = emb_cfg.get("base_url", "http://127.0.0.1:11434")
            batch = emb_cfg.get("batch_size", 32)
            ollama = OllamaEmbedder(emb_cfg["model"], base, batch)
            info["embedder"] = ollama.model_info()
            embedder = query_embedder = ollama
            # Query-time runtime options (e.g. {"num_gpu": 0}: embed questions on the CPU so
            # the answer model keeps the GPU, ADR-0004). Chunks still use the default device.
            if emb_cfg.get("query_options"):
                query_embedder = OllamaEmbedder(
                    emb_cfg["model"], base, batch, options=emb_cfg["query_options"]
                )
                info["query_options"] = emb_cfg["query_options"]
        texts = [c.text for c in chunks]
        if cfg.get("enrichment"):
            # Search on "context + text"; the chunks themselves (evidence) stay unchanged.
            if enrichment_root is None:
                raise EnrichmentError("this config needs enrichment_root (context sentences)")
            version = cfg["enrichment"]["version"]
            store = ContextStore(store_path(enrichment_root, chunking_version, version))
            texts = enriched_texts(chunks, store)
            info["enrichment"] = {"version": version, "file": str(store.path)}
        path = cache_path(cache_root, emb_cfg["model"], chunking_version)
        vectors, fresh = embed_with_cache(texts, embedder, path)
        info["embedded_now"] = fresh
        index = DenseIndex(chunks, vectors, query_embedder, emb_cfg.get("query_instruction"))
        return index, info
    if kind == "hybrid":
        parts, info = [], {}
        for i, component in enumerate(cfg["components"]):
            retriever, part_info = build_retriever(
                component, chunks, cache_root, chunking_version, embedder, None, enrichment_root
            )
            parts.append(retriever)
            if part_info:
                info[f"component_{i}_{component['type']}"] = part_info
        return HybridRetriever(parts, cfg["candidates"], cfg.get("rrf_k", 60)), info
    if kind == "rewrite":
        # Search with the question and with a model-written line of search terms, fused by
        # RRF (query_rewrite.py). The rewrite is search-only, never evidence.
        from ai_answerme.retrieval.query_rewrite import (
            REWRITE_PROMPTS,
            LLMQueryRewriter,
            RewriteFusionRetriever,
        )

        base, base_info = build_retriever(
            cfg["base"], chunks, cache_root, chunking_version, embedder, None, enrichment_root
        )
        rw = cfg["rewriter"]
        if rw["prompt_version"] not in REWRITE_PROMPTS:
            raise ValueError(f"unknown query rewrite prompt: {rw['prompt_version']}")
        if query_rewriter is None:
            from ai_answerme.generation.llm import OllamaChat

            options = {"temperature": 0, "seed": 1, "num_predict": 80, **(rw.get("options") or {})}
            generator = OllamaChat(
                rw["model"],
                rw.get("base_url", "http://127.0.0.1:11434"),
                options,
                False,  # thinking off: a line of terms needs no reasoning
                rw.get("keep_alive"),
            )
            query_rewriter = LLMQueryRewriter(generator, rw["prompt_version"], rw.get("max_terms"))
        info = {"base": base_info, "rewriter": rw}
        retriever = RewriteFusionRetriever(
            base, query_rewriter, cfg.get("candidates", 60), cfg.get("rrf_k", 60)
        )
        return retriever, info
    if kind == "rerank":
        base, base_info = build_retriever(
            cfg["base"], chunks, cache_root, chunking_version, embedder, None, enrichment_root
        )
        r = cfg["reranker"]
        if r.get("runtime", "transformers") != "transformers":
            raise ValueError(f"unknown reranker runtime: {r['runtime']}")
        scorer = reranker or Qwen3Reranker(
            r["model"],
            r.get("device", "cpu"),
            r.get("instruction", DEFAULT_INSTRUCTION),
            r.get("max_length", 2048),
            r.get("batch_size", 8),
            r.get("revision"),
        )
        info = {"base": base_info, "reranker": scorer.model_info()}
        retriever = RerankingRetriever(
            base, scorer, cfg["candidates"], cfg.get("fuse"), cfg.get("rrf_k", 60)
        )
        return retriever, info
    raise ValueError(f"unknown retriever: {kind}")
