# System Architecture

**Status:** describes the system as built · **Last updated:** 2026-12-23
**Decision basis:** [ADR-0001](architecture-decision-records/ADR-0001-modular-monolith.md)

## 1. Overview

AI-ANSWERME is a **modular monolith**: one Python package (`src/ai_answerme/`) with clear module boundaries, run as one process on one local machine. Offline pipelines (ingestion, indexing, evaluation) run as CLI scripts. Question answering runs in the Streamlit app or `scripts/ask.py`; there is no separate API.

```text
            OFFLINE (CLI scripts)                          ONLINE (per question)
 ┌──────────────────────────────────────────┐   ┌──────────────────────────────────────┐
 │ data/raw/lecture_notes/<subject>/*        │   │ Streamlit UI (or scripts/ask.py)     │
 │        │                                  │   │                    │                 │
 │        ▼                                  │   │                    ▼                 │
 │ ingestion: validate → hash → source_id    │   │ application: AnswerQuestion use case │
 │        │                                  │   │        │                             │
 │        ▼                                  │   │        ▼                             │
 │ document_processing: parse → normalise →  │   │ retrieval: subject filter → dense    │
 │   canonical document (elements+provenance)│   │   search on parts of slides → slides │
 │        │                                  │   │        │                             │
 │        ▼                                  │   │        ▼                             │
 │ chunking → storage (data/processed/)      │   │ generation: context assembly →       │
 │        │                                  │   │   grounded prompt → LLM → citation   │
 │        ▼                                  │   │   check → answer | insufficient      │
 │ indexing: vectors (data/indexes/)         │──►│                                      │
 └──────────────────────────────────────────┘   └──────────────────────────────────────┘
                     ▲                                            │
                     │          evaluation (CLI): runs retrieval  │
                     └──────────and generation against data/evaluation/*.jsonl
                                → reports/<experiment_id>/
```

## 2. Modules and responsibilities

| Module (`src/ai_answerme/…`) | Responsibility | Must not |
|---|---|---|
| `domain/` | Pydantic models: `SourceDocument`, `Element`, `Chunk`, `Citation`, `Answer`, `EvalRecord`. Pure, no I/O. | Import any other project module |
| `config/` | Load settings from env and `.env`. **Not present:** the empty placeholder package was removed on 2026-12-13 (owner decision). Versioned pipeline configs are JSON files under `configs/`, loaded by the module that uses them (for example `application.answering.load_config`) | Hold secrets in code |
| `ingestion/` | File validation (signature, size, zip limits), hashing, source IDs, ingestion reports | Parse content (delegates to `document_processing`) |
| `document_processing/` | Format-specific parsers (PDF, PPTX), normalisation, canonical representation, chunking | Know about indexes or models |
| `storage/` | Backups of the private data (`backup.py`). Processed documents are written by `ingestion/`, the vector cache by `retrieval/embeddings.py` | Contain retrieval logic |
| `retrieval/` | Dense parent-child search with a subject filter (default), plus the keyword, hybrid, rerank and other variants used in experiments; returns scored chunks with provenance | Generate text |
| `generation/` | Question routing, the pre-answer check that the notes cover the topic, context assembly, versioned prompts, LLM client, citation parsing and validation | Retrieve directly; it receives chunks |
| `application/` | Joins the steps into one answer (`answering.py`) and the app's question boxes into one question (`question_input.py`) | Contain parsing or model details |
| `evaluation/` | Dataset loading and validation, retrieval metrics, generation rubric capture, experiment reports | Write to the production corpus |
| `api/` | FastAPI routes: request validation, then a call to `application`. **Not present:** the empty placeholder package was removed on 2026-12-13 (owner decision); it is created when a client other than the Streamlit app needs it (ADR-0001) | Contain business logic |
| `ui/` | Streamlit student app (`streamlit_app.py`) and its pure display rules (`presenter.py`). Calls `application` directly in the same process | Contain retrieval, prompt or citation logic |
| `observability/` | Per-question traces (`tracing.py`, schema `trace-0.1`): one JSON line per question in `data/traces/<date>.jsonl` (gitignored) with retrieved chunk IDs, scores and citations, route, config/prompt/retrieval/model versions, timings and tokens. Written by `scripts/ask.py` and the app, which also shows them in its "Evidence and retrieval details" panel | Log secrets, evidence text, stack traces or full documents |

**Dependency direction:** `api` / `ui` → `application` → (`retrieval`, `generation`, `ingestion`, `document_processing`, `evaluation`) → (`storage`, `config`) → `domain`. Nothing depends on `api` or `ui`. `observability` may be used by any module.

## 3. Key data flows

### 3.1 Ingestion (offline)

1. Discover files under `data/raw/lecture_notes/<subject_id>/`. Only approved corpus folders are read ([ADR-0003](architecture-decision-records/ADR-0003-raw-data-layout.md)).
2. Validate each file. Compute its SHA-256 and derive `source_id`.
3. Parse into a canonical document: ordered elements, each with page/slide, heading path, element type and extraction method.
4. Normalise deterministically. Chunk with structure awareness.
5. Write one JSON file per source to `data/processed/documents/<subject_id>/`, the manifest to `data/processed/corpus_manifest.json`, and an ingestion report.
6. Embed the chunks when search first needs them, and cache the vectors in `data/indexes/embeddings/`.

Details: [ingestion-design.md](../design/ingestion-design.md).

### 3.2 Question answering (online)

1. Receive the question and `subject_id`, and validate them.
2. Choose the route: fast, or worked (with reasoning) for calculations, diagrams and configuration.
3. Retrieve the top 8 slides within the subject. Each carries scores and provenance. Check that they cover the topic; if not, stop and say so.
4. Assemble the context. Each chunk gets a citation handle (e.g. `[S3]`) that maps to `source_id` plus page/slide.
5. The LLM answers from that context only, citing handles. If the evidence is insufficient, it says so.
6. Post-processing checks that every cited handle exists in the supplied context. Citations that do not are flagged to the reader.
7. Return the answer, the resolved citations, the evidence snippets, and the versions used.

### 3.3 Evaluation (offline)

The evaluation runner loads a dataset version, runs retrieval and/or generation for each record, computes metrics and writes a versioned report. See [evaluation-framework.md](../evaluation/evaluation-framework.md).

## 4. Production / evaluation separation

| Production knowledge domain | Evaluation domain |
|---|---|
| `data/raw/lecture_notes/` | `data/raw/past_year_papers/` |
| `data/processed/`, `data/indexes/` | `data/evaluation/` (JSONL, DOCX sources, manifests) |
| | `data/assets/question_images/`, `answer_images/` |

- Ingestion code reads **only** corpus folders, never `past_year_papers/`, `evaluation/` or `assets/`. A test enforces this.
- Reference answers never enter an index. This prevents answer leakage.

## 5. Versioning and reproducibility

Every answer and evaluation report records these versions: `corpus_version` (set of source hashes), `parser_config`, `chunking_config`, `embedding_model`, `index_version`, `retrieval_config`, `llm_model` plus quantisation, `prompt_version` and `dataset_version`. Configs live in versioned files, not in code constants.

## 6. Deployment (MVP)

Single machine, single user. Python venv, plus Ollama as a local service ([ADR-0004](architecture-decision-records/ADR-0004-local-model-runtime.md)). The vector store is embedded or local ([ADR-0005](architecture-decision-records/ADR-0005-vector-store.md)). Docker is not required for the MVP and is not currently installed.

## 7. Open decisions

- When to add an API: only when a client other than the Streamlit app needs it ([ADR-0001](architecture-decision-records/ADR-0001-modular-monolith.md)).
