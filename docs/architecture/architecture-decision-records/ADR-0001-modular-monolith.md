# ADR-0001: Modular monolith in Python

- **Status:** Accepted (project direction in CLAUDE.md §4)
- **Date:** 2026-12-06

## Context

The system is a single-user, local RAG application with offline ingestion and evaluation pipelines. The ML ecosystem (parsers, embeddings, evaluation) is Python-first. No load, team size or deployment requirement calls for separate services.

## Decision

Build one Python package, `src/ai_answerme/`, with the module boundaries in [system-architecture.md](../system-architecture.md). Offline pipelines run as CLI scripts in `scripts/`. The UI starts as Streamlit. FastAPI, Pydantic and Uvicorn are added when a separate API is needed (Phase 5).

## Alternatives considered

| Option | Why not now |
|---|---|
| Microservices (ingestion, retrieval, generation services) | Operational overhead with no measured benefit for a single user |
| React/TypeScript frontend | A second language and build chain; Streamlit is enough to inspect evidence |
| Queue-based ingestion (Celery/Redis) | 41 files ingest offline; no concurrency bottleneck |

## Consequences

- Simple to run, debug and test. Module boundaries must be enforced by convention and review, since no process boundary enforces them.
- Revisit if multi-user deployment, independent scaling, or a non-Python UI becomes a requirement.
