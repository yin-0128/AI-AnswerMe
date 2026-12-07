# Retrieval Design

**Status:** Phase 3. BM25 baseline, dense and hybrid experiments run (2026-12-07). **Default: dense** `retrieval-0.4-dense-cpuq`: `retrieval-0.2-dense` with question embeddings computed on the CPU so `qwen3:8b` keeps the GPU (owner decision 2026-12-07; ADR-0004); no vector database (ADR-0005 accepted).

## 1. Pipeline

```
processed documents ──► chunking ──► index ──────────────► subject-filtered search ──► ranked chunks (with provenance)
(canonical-doc/0.1)     (chunk-page)   BM25 | dense | hybrid (RRF)
```

| Step | Code | Config (`configs/retrieval.json` = default; alternatives in `configs/experiments/`) |
|---|---|---|
| Chunking | `retrieval/chunking.py` | `chunking.version`, `strategy`, `max_words` |
| BM25 index and search | `retrieval/bm25.py` | `retriever.k1`, `retriever.b` |
| Embeddings (Ollama) + vector cache | `retrieval/embeddings.py` | `retriever.embedder.*` |
| Dense, RRF fusion, factory | `retrieval/retrievers.py` | `retriever.type` = `bm25` \| `dense` \| `hybrid` |
| Query construction | `evaluation/retrieval_eval.py::build_query` | `query.include_parent_context` |
| Metrics | `evaluation/retrieval_metrics.py` | `evaluation.ks`, `ndcg_k`, `split` |
| Experiment runner | `scripts/eval_retrieval.py` | `--config`, `--dataset`, `--split` |

Run: `python scripts/eval_retrieval.py [--config <file>] [--split development|validation]`. Output: `data/processed/chunks/<chunking version>.jsonl` and `reports/retrieval/<timestamp>-<config_version>.{md,json}`. Each report records the config, the corpus version, the dataset file and its SHA-256, the environment, timing, per-record ranks and the top retrieved chunks.

## 2. Chunking: `chunk-page-0.1`

- **One chunk per page or slide.** Slides are small (median 45 words; 99% have 222 or fewer), and they are the unit that students, citations and the relevance labels refer to.
- **Heading prefix.** The heading path is the first line of every chunk. A title or heading element equal to that heading is not repeated, since repeating it would double its BM25 weight.
- **Speaker notes** that passed the ingestion filter are included, prefixed `[Speaker notes]`.
- **Large pages.** A page over `max_words` (300) is split at element boundaries. The parts share `parent_id = <source_id>#p<page>`. Currently 10 pages are split.
- **Pictures.** Elements with no text, such as unextracted pictures, are not indexed. A label that points only at a picture-only page is reported as *unreachable*.
- **IDs.** `chunk_id` = hash of source ID, chunking version and element IDs, so it is deterministic.
- **Word counts** are whitespace words, not model tokens. A model tokenizer will be used once one is selected.

## 3. Baseline retriever: BM25

- Okapi BM25 with k1 1.2 and b 0.75 and Lucene's non-negative IDF. It's implemented in-house (about 50 lines) rather than adding a dependency.
- IDF is computed over the whole corpus, and the subject filter is applied at search time.
- **Tokenizer:** lowercase alphanumeric. Dotted, slashed and hyphenated tokens (`155.1.152.0/21`, `802.11`, `round-robin`) are kept whole and also split into their parts.
- **Not included:** no stemming and no stop words. Each would be a separate experiment.
- **Query:** parent context plus subquestion text, with a subject filter from the record's `subject_id`.

## 3a. Dense and hybrid retrievers

- **Dense.** `qwen3-embedding:0.6b` through Ollama at `http://127.0.0.1:11434`.
  - Chunks are embedded as they are. Queries carry the Qwen3 instruction `Instruct: Given a university exam question, retrieve lecture slides that contain the answer
Query: …`.
  - Vectors are L2-normalised, and search is exact cosine in numpy with the subject filter.
  - Vectors are cached in `data/indexes/embeddings/<model>/<chunking version>.npz`, keyed by chunk-text SHA-256, so only changed chunks are re-embedded. Re-embedding is not bit-exact on GPU (see ADR-0004), so results reproduce exactly from the cache.
- **Hybrid.** Reciprocal Rank Fusion (RRF) with rrf_k 60 over the top 50 candidates of BM25 and of dense, equally weighted.
- **Tests.** Unit tests use a deterministic fake embedder, so CI never needs Ollama.

## 4. Metric definitions

These are fixed in `retrieval_metrics.py` and were defined before scores were inspected.

- **Labels.** Labels come from `relevant_locations`. A chunk's relevance is the highest label among the pages it covers.
- **Required pages** are the relevance-2 pages, or the relevance-1 pages if a record has no relevance-2 page.
- **Hit@K:** 1 if any of the top K chunks covers a required page.
- **Recall@K** is measured per page. A record labelled with 15 slides cannot reach 1.0 at K = 5.
- **Precision@K:** the share of the top K chunks with relevance of at least 1.
- **MRR:** 1 divided by the rank of the first chunk that covers a required page.
- **nDCG@K:** gain is 2^rel − 1; the ideal ranking is taken over all chunks of the subject.
- **Held-out split.** The `test` split is refused unless `--allow-test` is passed.

## 5a. Results on `eval-all-v0.3` (same configs and corpus `5c9e1a59c3de`, 2026-12-07)

v0.3 contains the owner-reviewed reference answers. During that review the owner also revised the relevant locations of 5 records:
- OOSAD Q1A: added p21.
- OS Q1B-V: removed slide 37.
- OS Q1C-I and Q1C-III: `os_notes_01` added as the main source.
- TCP/IP Q1B: added p9.

**These scores rose because the labels changed, not because retrieval improved.** Compare configs only within the same dataset version.

| Config | Hit@5 | Hit@10 | Recall@10 | Recall@20 | MRR | nDCG@10 | Query p50 |
|---|---|---|---|---|---|---|---|
| `retrieval-0.1` BM25 | 0.471 | 0.588 | 0.358 | 0.513 | 0.297 | 0.287 | 4 ms |
| `retrieval-0.2-dense` | **0.706** | **0.706** | **0.534** | **0.703** | **0.573** | **0.467** | 135 ms |
| `retrieval-0.4-dense-cpuq` (default; CPU queries, 8B loaded) | **0.706** | **0.706** | **0.534** | **0.703** | **0.573** | 0.460 | 272 ms |
| `retrieval-0.3-hybrid` | 0.529 | **0.706** | 0.532 | 0.687 | 0.369 | 0.394 | 143 ms |

MRR per subject:

| Subject | BM25 | Dense | Hybrid |
|---|---|---|---|
| OOSAD | 0.833 | 0.875 | 1.000 |
| Operating Systems | 0.120 | 0.471 | 0.161 |
| TCP/IP | 0.156 | 0.500 | 0.208 |

Dense remains the best retriever overall. Most of the gain on OS comes from the new `os_notes_01` labels, which dense ranks highly.

## 5b. pptx-0.4 OCR corpus (`a24541bf84af`, 2,187 chunks) on `eval-all-v0.3` (2026-12-07)

Only the corpus changed: picture-placeholder figures, plus OCR text of PPTX pictures (ingestion-design.md §8).

| Config | Hit@5 | Hit@10 | Recall@10 | Recall@20 | MRR | nDCG@10 |
|---|---|---|---|---|---|---|
| Dense `retrieval-0.4-dense-cpuq`, before OCR | 0.706 | 0.706 | 0.515 | 0.703 | **0.573** | **0.460** |
| Dense, with OCR | 0.706 | 0.706 | **0.545** | **0.762** | 0.531 | 0.434 |
| BM25, before OCR | 0.471 | 0.588 | 0.358 | 0.513 | 0.297 | 0.287 |
| BM25, with OCR | 0.471 | 0.588 | 0.345 | 0.525 | 0.289 | 0.262 |

**Mixed result:**
- With dense retrieval, OCR brings more required pages into the top 10 and 20 (OS Q1B-I Recall@10 0.33 → 1.0).
- The first relevant hit ranks lower on average:
  - OOSAD Q1B's slide 13 fell from rank 1 to rank 4, behind same-topic neighbours.
  - The 7-state diagram (OS Q1A) still ranks only about 16th, behind the 2-state and 5-state diagram slides. Its title, "Two Suspend States", does not say "7-state".
- Because generation reads the top 8 chunks, recall is what matters for answers. Generation improved (generation-design.md §3), so OCR is kept.

, development split, 17 records, corpus `5c9e1a59c3de`)

These come from 17 pilot records, so they are indicative only. Every record is in the development split, so these numbers can be used to guide changes.

| Config | Hit@5 | Hit@10 | Recall@10 | Recall@20 | MRR | nDCG@10 |
|---|---|---|---|---|---|---|
| `retrieval-0.1` baseline (BM25, parent context) | 0.471 | 0.588 | 0.397 | 0.542 | 0.311 | 0.298 |
| `retrieval-0.1-noctx` (subquestion text only) | 0.412 | 0.588 | 0.309 | 0.388 | 0.280 | 0.261 |
| `retrieval-0.2-dense` (Qwen3-Embedding-0.6B) | **0.588** | 0.588 | 0.446 | **0.600** | **0.495** | **0.416** |
| `retrieval-0.3-hybrid` (RRF of BM25 and dense) | 0.529 | 0.588 | **0.473** | 0.599 | 0.367 | 0.380 |

Latency (query p50):

| Retriever | Query p50 |
|---|---|
| BM25 | ~5 ms |
| Dense | 136 ms (almost all of it is query embedding) |
| Hybrid | 170 ms |

MRR per subject:

| Subject | BM25 | Dense | Hybrid |
|---|---|---|---|
| OOSAD | 0.833 | 0.875 | 1.000 |
| Operating Systems | 0.148 | 0.323 | 0.156 |
| TCP/IP | 0.156 | 0.500 | 0.338 |

**Per-record comparison:**
- **Dense beats BM25 on 6 records:** OOSAD Q1A; OS Q1B-I, Q1B-V and Q1C-II; TCP/IP Q1A-I and Q1A-II.
- **Dense is worse on 2 records:**
  - OOSAD Q1C-I: MRR 1.0 → 0.5.
  - TCP/IP Q1B: 0.12 → 0. This question needs the exact "gateway / last usable IP" rule, where lexical matching helps.
- **No retriever finds 6 records in its top 10:** OS Q1A, Q1B-III (best rank about 10–13), Q1B-IV, Q1C-I and Q1C-III, and TCP/IP Q1C. These depend on an exam-paper figure or on a diagram slide.
- **Hybrid** with equal RRF weights is pulled down by BM25 on OS and TCP/IP. The data does not justify it over dense alone.

With 17 records, a single record changes MRR by up to 0.06, so these differences are indicative only.

The MRR for each subject on the baseline:

| Subject | MRR |
|---|---|
| OOSAD | 0.833 |
| Operating Systems | 0.148 |
| TCP/IP | 0.156 |

Leaving out the parent context helps TCP/IP but hurts the other two subjects, so the baseline keeps the context.

### Failure analysis (baseline)

1. **The question depends on a figure in the exam paper.** Examples: OS Q1C ("Figure 1.1 … Process C and D"), TCP/IP Q1C ("error … in Figure I"). The deciding information is in the image. The long parent context describes that figure and dominates the lexical query.
2. **Wording mismatch.** For example, "the user finishes inputting data" should match "the event occurs: Blocked → Ready". Lexical retrieval can't connect these, so this is the main case for dense retrieval.
3. **Pages with little text.** For example, the 7-state model slide (`os_notes_02` p32) is mostly a diagram with 15 words of labels. Exercise slides in the same deck share the query's words and rank above it.
4. **Arrow symbols lost.** Symbol-font arrows (`U+F0AE`) in the OS slides are not normalised, so transitions read "Blocked  Blocked/Suspend". This is an ingestion follow-up (§6).

## 6. Next experiments (one variable each, development split)

1. **Default chosen: dense** (`retrieval-0.2-dense`, owner decision 2026-12-07). Re-check hybrid with weighted RRF once the dataset has more questions, and only on development data.
2. **Label more questions (Step A).** This is the biggest lever for trustworthy comparisons. The validation split is still empty.
3. **Query handling for long parent contexts.** For example, weight the subquestion text above the context.
4. **Ingestion: map Symbol-font private-use arrows to `→`.** This needs a `pptx` format version bump.
5. **Optional reranking** (Qwen3-Reranker candidate). Adopt only if the gain justifies the latency.
