"""Dense and parent-child retrievers, and a factory from configuration (retrieval-design.md).

All retrievers share ``search(query, k, subject_id) -> list[ScoredChunk]`` so the evaluation
runner can compare them on identical inputs.
"""

from __future__ import annotations

import statistics
from pathlib import Path

import numpy as np

from ai_answerme.domain.corpus import Chunk, SourceDocument
from ai_answerme.domain.removed import RemovedSettingError
from ai_answerme.retrieval.bm25 import BM25Index, ScoredChunk
from ai_answerme.retrieval.chunking import child_chunks
from ai_answerme.retrieval.embeddings import (
    Embedder,
    OllamaEmbedder,
    cache_path,
    embed_with_cache,
    format_query,
)

# Search experiments that were measured, not adopted and removed on 2026-12-23. Their configs
# stay as records of the reported results; running one needs the code at this commit.
LAST_WITH_SEARCH_EXPERIMENTS = "63c6189"
_REMOVED_TYPES = {
    "hybrid": "hybrid search (retrieval-design.md §3a, §5j)",
    "rerank": "the reranker (retrieval-design.md §5c)",
    "rewrite": "query rewriting (retrieval-design.md §5f, §5g)",
    "glossary": "the course glossary (retrieval-design.md §5k)",
}
_REMOVED_OPTIONS = {
    "enrichment": "context sentences (retrieval-design.md §5d)",
    "fuse_with_parent": "fusion with the page ranking (retrieval-design.md §5i)",
}


def reject_removed_retriever(cfg: dict, config_version: str | None = None) -> None:
    """Refuse a retriever config that needs a removed experiment."""
    name = _REMOVED_TYPES.get(cfg["type"])
    name = name or next((n for key, n in _REMOVED_OPTIONS.items() if cfg.get(key)), None)
    if name:
        raise RemovedSettingError(config_version, name, LAST_WITH_SEARCH_EXPERIMENTS)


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


class ParentChildRetriever:
    """Small-to-big retrieval (retrieval-design.md §5i): search child chunks, return parents.

    A parent's score is its best child's score; parents keep the order in which their first
    child appears. Results are always parent chunks (pages), so metrics and answer context
    use the same units as page retrieval.
    """

    def __init__(self, child_index: DenseIndex, parents: list[Chunk], candidates: int):
        self.child_index = child_index
        self.parents = {p.chunk_id: p for p in parents}
        missing = {c.parent_id for c in child_index.chunks} - set(self.parents)
        if missing:
            raise ValueError(f"children point to unknown parents: {sorted(missing)[:3]}")
        self.candidates = candidates

    def search(self, query: str, k: int, subject_id: str | None = None) -> list[ScoredChunk]:
        seen: dict[str, float] = {}
        for hit in self.child_index.search(query, self.candidates, subject_id=subject_id):
            if hit.chunk.parent_id not in seen:
                seen[hit.chunk.parent_id] = hit.score
            if len(seen) == k:
                break
        return [
            ScoredChunk(self.parents[pid], score, rank)
            for rank, (pid, score) in enumerate(seen.items(), start=1)
        ]


def build_retriever(
    cfg: dict,
    chunks: list[Chunk],
    cache_root: Path,
    chunking_version: str,
    embedder: Embedder | None = None,
    documents: list[SourceDocument] | None = None,
    config_version: str | None = None,
):
    """Returns (retriever, info) where info records model versions and embedding work.
    ``embedder`` overrides the configured runtime (for tests). ``documents`` (the canonical
    documents behind ``chunks``) are needed by ``parent_child``. ``config_version`` names the
    config in the error for a removed experiment."""
    reject_removed_retriever(cfg, config_version)
    kind = cfg["type"]
    if kind == "parent_child":
        if documents is None:
            raise ValueError("parent_child retrieval needs the canonical documents")
        ch = cfg["children"]
        children = [
            child
            for doc in sorted(documents, key=lambda d: d.source_id)
            for child in child_chunks(doc, chunks, ch["version"], ch["min_words"], ch["max_words"])
        ]
        child_version = f"{chunking_version}+{ch['version']}"
        child_index, child_info = build_retriever(
            cfg["base"],
            children,
            cache_root,
            child_version,
            embedder,
            config_version=config_version,
        )
        retriever = ParentChildRetriever(child_index, chunks, cfg["candidates"])
        info = {
            "children": {
                "version": ch["version"],
                "count": len(children),
                "median_words": statistics.median(c.token_count for c in children)
                if children
                else 0,
            },
            "child_index": child_info,
        }
        return retriever, info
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
        path = cache_path(cache_root, emb_cfg["model"], chunking_version)
        vectors, fresh = embed_with_cache(texts, embedder, path)
        info["embedded_now"] = fresh
        index = DenseIndex(chunks, vectors, query_embedder, emb_cfg.get("query_instruction"))
        return index, info
    raise ValueError(f"unknown retriever: {kind}")
