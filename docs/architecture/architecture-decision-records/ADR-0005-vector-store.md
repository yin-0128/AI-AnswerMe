# ADR-0005: Vector store

- **Status:** Proposed. Decided in Phase 3.
- **Date:** 2026-12-06

## Context

Corpus size is small: 2,174 pages/slides, so probably tens of thousands of chunks at most. Requirements: metadata filtering by `subject_id`, persistence, reproducible rebuilds, and payloads that carry provenance. Docker is not installed.

## Options

| Option | Pros | Cons |
|---|---|---|
| **Qdrant (local/embedded mode via `qdrant-client`)** | Payload filtering, hybrid-ready, can move to server mode later | Extra dependency; server mode needs Docker or a binary |
| **FAISS + JSON/Parquet metadata** | Minimal, fast, fully local | Filtering and persistence are hand-built |
| **Chroma** | Simple API, metadata filters | Heavier dependency tree; less control |

## Proposed approach

Start Phase 3 with a **BM25 lexical baseline** (no vector store needed), then add dense retrieval. Benchmark the vector store options on the actual chunk set for filtering correctness, build time, query latency, and operational simplicity. At this scale, simplicity matters most.

`.env.example` currently lists `QDRANT_URL`. Keep it as a placeholder until this ADR is accepted.

## Evidence so far (2026-12-07)

- **Current setup.** The dense experiment uses exact (brute-force) cosine search in numpy over 2,122 × 1,024 float32 vectors (about 8.7 MB), with the subject filter applied in memory. The search takes a few milliseconds; the query embedding (~130 ms) dominates.
- **Storage.** Vectors are cached in `data/indexes/embeddings/<model>/<chunking version>.npz`, keyed by chunk-text hash.
- **What this means.** At this corpus size no vector database is needed for quality or speed. Qdrant, FAISS or Chroma would only add operational parts.
- **Recommendation for the owner's decision.** Accept "no vector store for the MVP: numpy exact search plus the `.npz` cache". Revisit if the corpus grows by about 10× or more, if several users need concurrent persistent indexes, or if filtering needs grow beyond subject and source.
