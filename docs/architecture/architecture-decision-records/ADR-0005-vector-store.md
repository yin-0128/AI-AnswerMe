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
