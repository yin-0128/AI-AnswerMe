# Retrieval Design

**Status:** Phase 3 baseline implemented (2026-12-07) · dense and hybrid retrieval pending approval

## 1. Pipeline

```
processed documents ──► chunking ──► index ──► subject-filtered search ──► ranked chunks (with provenance)
(canonical-doc/0.1)     (chunk-page)   (BM25)
```

| Step | Code | Config (`configs/retrieval.json`) |
|---|---|---|
| Chunking | `retrieval/chunking.py` | `chunking.version`, `strategy`, `max_words` |
| BM25 index and search | `retrieval/bm25.py` | `retriever.k1`, `retriever.b` |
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

## 5. Results (`eval-all-v0.2`, development split, 17 records, corpus `5c9e1a59c3de`)

These come from 17 pilot records, so they are indicative only. Every record is in the development split, so these numbers can be used to guide changes.

| Config | Hit@5 | Hit@10 | Recall@10 | Recall@20 | MRR | nDCG@10 |
|---|---|---|---|---|---|---|
| `retrieval-0.1` baseline (BM25, parent context) | 0.471 | 0.588 | 0.397 | 0.542 | 0.311 | 0.298 |
| `retrieval-0.1-noctx` (subquestion text only) | 0.412 | 0.588 | 0.309 | 0.388 | 0.280 | 0.261 |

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

1. **Dense retrieval.** Needs an embedding model and runtime; awaiting owner approval (ADR-0004).
2. **Hybrid.** BM25 plus dense, fused with Reciprocal Rank Fusion (RRF), if dense retrieval alone is not clearly better.
3. **Query handling for long parent contexts.** For example, weight the subquestion text above the context.
4. **Ingestion: map Symbol-font private-use arrows to `→`.** This needs a `pptx` format version bump.
5. **Optional reranking** (Qwen3-Reranker candidate). Adopt only if the gain justifies the latency.
