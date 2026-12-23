# Retrieval Design

**Status:** in use; work on search stopped on 2026-12-23 (owner decision, search-improvement-design.md §4a). Hybrid search, the reranker, context sentences, query rewriting, the glossary and page fusion were removed from the code that day; the last commit with them is `6286fd1`. **Default since 2026-12-14: parent-child** `retrieval-0.12-parent-child` (§5i; owner decision, confirmed on validation 2026-12-14): small child chunks are searched with the same dense embedder and each page is returned as its best child. Previous default: dense `retrieval-0.4-dense-cpuq` (`configs/retrieval.json`), with question embeddings computed on the CPU so `qwen3:8b` keeps the GPU (owner decision 2026-12-07; ADR-0004). No vector database (ADR-0005 accepted).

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
| Dense, parent-child, factory | `retrieval/retrievers.py` | `retriever.type` = `bm25` \| `dense` \| `parent_child` |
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
- **Hybrid** (removed from the code on 2026-12-23 (not adopted); the last commit with it is `6286fd1`). Reciprocal Rank Fusion (RRF) with rrf_k 60 over the top 50 candidates of BM25 and of dense, equally weighted.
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

## 5c. Reranker experiment: Qwen3-Reranker-0.6B (`eval-all-v0.4`, development split, 17 records, 2026-12-07)

**Setup:**
- `retrieval/reranker.py`, retriever type `"rerank"`, removed from the code on 2026-12-23 (not adopted); the last commit with it is `6286fd1`.
- The default dense retriever (`retrieval-0.4`) proposes 30 candidates. `Qwen/Qwen3-Reranker-0.6B` rescores them with the yes/no last-token method from the model card. It runs on transformers + torch, pinned to revision `e61197ed45024b0ed8a2d74b80b4d909f1255473`.
- The input is the heading path plus the chunk text.
- `"fuse": "rrf"` optionally fuses the dense and reranker rankings (RRF, k=60).
- For this retrieval-only test the reranker ran on the GPU (fp16) with qwen3:8b unloaded. In the answer pipeline it would have to run on the CPU, at about 1 s per candidate.

| Config | MRR | Recall@5 | Recall@10 | Recall@20 | nDCG@10 | Query p50 |
|---|---|---|---|---|---|---|
| `retrieval-0.4-dense-cpuq` (default) | **0.531** | 0.386 | 0.545 | 0.762 | **0.432** | 0.3 s |
| `retrieval-0.6-rerank30-gpu` | 0.489 | 0.268 | 0.549 | 0.832 | 0.405 | 1.8 s |
| `retrieval-0.7-rerank30-rrf-gpu` | 0.417 | **0.410** | **0.563** | **0.840** | 0.423 | 1.8 s |

MRR by subject (dense / rerank / rrf):

| Subject | dense | rerank | rrf |
|---|---|---|---|
| OOSAD | 0.69 | 1.00 | 0.88 |
| OS | 0.48 | 0.24 | 0.32 |
| TCP/IP | 0.50 | 0.54 | 0.18 |

**Reading:**
- **Where the reranker helps:**
  - OOSAD.
  - The chained OS parts: the 7-state material moves from rank 19 to 9 for Q1B-III, and from unranked to 16 for Q1B-IV.
- **Where it hurts:**
  - Questions that dense already ranked first: OS Q1C-II drops from 1 to 11, OS Q1C-III from 1 to 8.
  - The TCP/IP VLSM pages.
- **The 7-state slide (`os_notes_02` slide 32) still scores only 0.19** for OS Q1A, behind the 2-state model slide. The 0.6B model, like the 0.6B embedder, does not link "7-State process model" to a slide titled "Two Suspend States".
- **Decision:** not adopted. The rule was MRR and recall@10 at least as good as dense, and no subject losing more than 0.05 MRR; neither config meets it. The code stays, so a larger reranker can be tested later if the hardware allows. The 4B model cannot share the 8 GB GPU with qwen3:8b.

## 5d. Contextual enrichment: `retrieval-0.8-dense-ctx` (accuracy-strategy.md S3, 2026-12-09)

**Design** (`retrieval/enrichment.py`, `scripts/enrich_chunks.py`; removed from the code on 2026-12-23 (not adopted); the last commit with it is `6286fd1`):
- Offline, qwen3:8b writes one or two sentences (at most 50 words) per chunk. They say what the slide covers and where it fits in the deck.
- **Inputs:** the deck title (first slide), the titles of up to 2 slides on each side in the same deck, and the slide text (at most 400 words). The prompt contains only lecture-note material: no exam questions or reference answers, so the step cannot leak answers.
- **Search only:** the dense index embeds `context + "
" + chunk text`. The chunk given to the answer model, shown as evidence and cited is unchanged. The embedding cache is keyed by text hash, so enriched and plain texts are cached side by side.
- **Storage:** sentences go to `data/processed/enrichment/<chunking_version>/<enrichment_version>.jsonl` (private, not committed), one row per chunk with chunk id, source, page, text hash, sentence and versions, plus a `.meta.json` with the writer model and digest. Reviewers can read and correct the file. Generation is resumable; a changed chunk gets a new sentence.
- **Safety:** a config with `enrichment` refuses to build an index if any chunk lacks a sentence, so enriched and plain chunks are never mixed silently.
- **Deviation from S3 as written:** fast mode (no thinking) instead of thinking mode. Writing a situating sentence needs no multi-step reasoning, and fast mode takes about 1 s per chunk (about 45 min for 2,187 chunks) instead of an estimated 6–12 h. If the spot check or the metrics show weak sentences, a thinking-mode version (`ctx-0.2`) is the next variant.
- **Spot check** (Claude's reading, 25 sentences across the three subjects, including OS deck 2 slides 30–33): all were faithful to the slide, with no invented facts. Slide 32 (the two-suspend-state diagram) now reads "Process State Transition Diagram with Two Suspend States … in a virtual memory system". It does not say "seven-state", which is not written on the slide. Many sentences repeat the deck topic ("fits within the lecture on…"); this is harmless for search but adds no information.

**Results** (`eval-all-v0.5`, development split, 86 records; Ollama 0.40.21; all three runs embedded in one fresh cache, `data/indexes/ollama-0.40.21`, because 0.40.21 vectors differ slightly from the 0.30.11 cache, cosine about 0.9994):

| Config | MRR | Recall@5 | Recall@10 | Recall@20 | nDCG@10 |
|---|---|---|---|---|---|
| `retrieval-0.4` (default, plain dense) | 0.640 | 0.589 | 0.724 | 0.852 | 0.608 |
| `retrieval-0.8` (enriched dense) | 0.637 | 0.629 | **0.755** | 0.861 | 0.632 |
| `retrieval-0.9` (RRF of plain + enriched) | **0.674** | **0.645** | 0.745 | **0.871** | **0.639** |

| Subject (records) | MRR 0.4 / 0.8 / 0.9 | Recall@10 0.4 / 0.8 / 0.9 |
|---|---|---|
| OOSAD (27) | 0.589 / **0.749** / 0.699 | 0.792 / **0.845** / 0.825 |
| Operating Systems (33) | **0.728** / 0.584 / 0.679 | **0.762** / 0.716 / 0.716 |
| TCP/IP (26) | 0.581 / 0.587 / **0.643** | 0.606 / **0.710** / 0.698 |

- **Enrichment helps OOSAD and TCP/IP and hurts Operating Systems.** Most OS losses are a relevant slide moving from rank 1 to 2, which matters little at the answer model's 8-chunk context. Recall@10 falls by 0.046, though (2–3 records). A likely cause is that sentences on neighbouring OS slides repeat the same lecture topic and make them look alike.
- **Fusion (0.9)** gives the best MRR, recall@5 and recall@20 overall and halves the OS MRR loss, but still misses the S3 rule "at least as good in every subject" for OS.
- The 7-state diagram question (OS Q1A) improves from rank 3 to 2; Q1B-IV stays out of the top 10 (18 → 20).
- Query time: about 0.75 s p50 for 0.9, which embeds the question twice on the CPU.
- **Not adopted as the default yet.** The deciding test is generation: `route-0.5` (= `route-0.2` with `retrieval-0.9`) against `route-0.2`. A thinking-mode or less repetitive prompt (`ctx-0.2`) is the variant to try if OS stays worse.

**Generation test** (`route-0.5` against `route-0.2`; same runtime, Ollama 0.40.21 with the q8 cache, cold; 86 records; Claude's reading):

| | `route-0.2` (plain) | `route-0.5` (enriched RRF) |
|---|---|---|
| All | **59%** | 56% |
| OOSAD | 83% | **87%** |
| Operating Systems | **42%** | 35% |
| TCP/IP | **56%** | 52% |
| Fast route | 76% | 75% |
| Worked route | **38%** | 33% |
| Calculation | **44%** | 36% |
| Cut off (T) | **5** | 9 |
| Worked p50 | **77 s** | 92 s |
| Retrieval p50 | 1.6 s | 1.7 s |

- 6 answers got better and 10 got worse. 4 of the worse ones are new cut-offs on the worked route, which is the noisiest part of the run. Leaving cut-offs aside, it is still 5 better against 6 worse.
- The per-subject changes follow the retrieval results: OOSAD gains, and Operating Systems loses most (Q3D C→W, Q4C-I P→W, Q5A-I and Q5B P→X).
- The enriched slides also make prompts slightly longer (median 1,548 against 1,515 tokens), and worked answers run longer.
- **Decision: not adopted.** `route-0.2` stays the working config. The code, configs and sentence file are kept. The pilot set is small (86 records, single run), so a 3-point gap is within noise, but nothing here shows a gain. Revisit only with a changed prompt (`ctx-0.2`, less repetition of the deck topic) and confirm on the validation split once it has records.

## 5e. TCP/IP miss analysis (`retrieval-0.4`, `eval-all-v0.7`, development, 2026-12-11)

**Why:** TCP/IP is the weakest subject on every split. On test, recall@10 was 0.38 and hit@10 0.55, and the answer score was 43%. This analysis uses development only. Report: `reports/retrieval/20261211-000640-retrieval-0.4-dense-cpuq`. It reproduces §5d exactly: MRR 0.641; TCP/IP MRR 0.581, recall@10 0.606, hit@10 0.731.

**The TCP/IP development data is narrow:** 26 records from one paper (UCCN2243_MAY2025) and only 5 parent questions. Validation has the same shape: 24 records, one paper, 5 parents. Subquestions share their parent's long scenario and figure description, so misses come in clusters, and one fix or failure moves several records at once.

**Misses** (recall@10 below 1). The ranks are those of the required slides.

| Records | Cause | Full query | Subquestion only |
|---|---|---|---|
| Q1B (gateway = last usable IP) | The shared VLSM scenario drowns the subquestion | 86 / 88 | **3** / 23 |
| Q2B (default routes) | Same; the label is an IPv6 slide (`04#p89`, "Similar to IPv4… ::/0") for an IPv4 question | 65 | **7** |
| Q2A-I/II ("Router R1 configurations") | The subquestion is too short to stand alone and needs the scenario | 19 / 20 | 247 |
| Q3A-I (IPv6 "Auto Config" address) | Different words: the slides say "EUI-64" and "interface ID"; MAC addresses in the query add noise | 22–196 | 24–233 |
| Q3A-II, Q3A-III (IPv6 interface and static-route commands) | Command-syntax slides rank below the IPv6 "subnet rule" slides | 8–26 | 11–64 |
| Q1C (wrong link type in the figure) | Labelled `insufficient_evidence`; the labels point to subnet rule #7 slides | 26+ | 41+ |
| Q1A-I/II (VLSM plan) | Not a real miss: MRR 1.0, but 15 required pages, so recall@10 is at most 10/15 | — | — |
| Q5A-II, Q5B-I/II | Partial: one of 2–3 pages at rank 18–20 | — | — |

**Query variants tried (exploratory, development only; scratch script, no code change):**

| Variant | All MRR / recall@10 | TCP/IP MRR / recall@10 |
|---|---|---|
| full query (default) | 0.641 / 0.724 | 0.581 / 0.606 |
| subquestion only | 0.483 / 0.607 | 0.409 / 0.556 |
| without the parent context (figure text kept) | 0.517 / 0.625 | 0.450 / 0.540 |
| without the figure text | 0.640 / 0.727 | 0.577 / 0.596 |
| RRF(full, subquestion only) | 0.608 / 0.673 | 0.590 / 0.575 |
| RRF(full, without context) | 0.603 / 0.683 | 0.566 / 0.570 |
| RRF(full, without figure) | 0.646 / 0.730 | 0.581 / 0.606 |
| full, duplicate pages removed | unchanged | unchanged (only 0.02 duplicate slots per top 10) |

**Findings:**
- No reordering or fusion of the question's own text helps TCP/IP. When the subquestion is self-contained, the context hurts. When it is short, the context is needed. A fixed rule can't satisfy both. The misses that are left need words that are not in the question at all, such as "EUI-64", `ip route`, or "last usable IP".
- Earlier results stand: BM25 and hybrid search hurt TCP/IP (§5b), the 0.6B reranker was not adopted (§5c), and enrichment helped TCP/IP recall but lost on generation (§5d).
- Candidate next experiment: **query rewriting.** The answer model, in fast mode, would write a short search query in lecture-note terms from the subquestion and its scenario. That query would be fused (RRF) with the full query. This is a CLAUDE.md §13.3 candidate. It adds one LLM call (a few seconds) before search and can bring in wrong terms, so it needs its own decision rule fixed before the run, and checks on all three subjects.
- One labelling question for the owner, with no change made: Q2B (IPv4 default routes) is labelled with the IPv6 default-route slide. Is there an IPv4 default-route slide in the notes?

## 5f. Query rewriting: `retrieval-0.10-rewrite` (development, 2026-12-11)

**Design** (`retrieval/query_rewrite.py`, retriever type `rewrite`; removed from the code on 2026-12-23 (not adopted); the last commit with it is `6286fd1`):
- qwen3:8b, thinking off, writes one line of 5–15 search terms in lecture-note vocabulary (`rewrite-0.1`). The input is the same query text the search uses (scenario plus subquestion).
- That line is searched separately with the same dense index. The two rankings are fused by RRF (60 candidates each, rrf_k 60). An empty rewrite falls back to the plain ranking.
- Search only: the terms are never shown to the answer model or used as evidence. The prompt contains no reference answers.
- **Difference from `expand-0.1`** (generation-design.md §3c, no gain on 17 records): terms instead of an invented passage, and fusion instead of appending. A wrong rewrite can add candidates but cannot replace the original ranking.
- The report keeps each rewrite (`rewritten_query`). The query latency includes the LLM call.

**Decision rule, fixed before the run** (development, against `retrieval-0.4` in §5e):
1. TCP/IP improves: MRR above 0.581 and recall@10 above 0.606.
2. No real loss elsewhere: overall MRR and recall@10 at least 0.641 and 0.724, and recall@10 for OOSAD and Operating Systems no more than 0.03 below 0.792 and 0.762 (about one record).
3. Only if 1 and 2 pass: one development generation run of route-1.1 with this retrieval, cold. Its exam score must not be lower than route-1.1's 59% (Claude's reading), and the probes refused must not fall below route-1.1's 26/29.
4. Adoption as the default needs the owner's approval. Validation is used only to confirm, once, and is reported as already seen.

**Result** (`reports/retrieval/20261211-003826-retrieval-0.10-rewrite`, same corpus and runtime as §5e):

| | MRR 0.4 → 0.10 | Recall@10 | Hit@10 | Recall@20 |
|---|---|---|---|---|
| All (86) | 0.641 → 0.638 | 0.724 → **0.757** | 0.837 → **0.884** | 0.850 → 0.839 |
| OOSAD (27) | 0.590 → **0.660** | 0.792 → 0.779 | 0.889 → 0.926 | 0.875 → 0.855 |
| Operating Systems (33) | **0.729** → 0.655 | **0.762** → 0.725 | **0.879** → 0.849 | **0.912** → 0.861 |
| TCP/IP (26) | 0.581 → 0.594 | 0.606 → **0.773** | 0.731 → **0.885** | 0.745 → 0.794 |

- **TCP/IP gains where §5e predicted:**
  - NAT/PAT configuration (Q2A-I/II): recall@10 0 → 1.
  - IPv6 static routes (Q3A-III): 0 → 1.
  - EUI-64 (Q3A-I): 0 → 0.33.
  - IPv6 commands (Q3A-II): 0.25 → 0.5.
  - Packet sniffing and fragmentation: partial → full.
  - Q1B (last usable IP) and Q2B (default routes) are still missed.
- **Operating Systems loses:**
  - The scheduling-figure questions (Q1C-I, Q1C-III: rank 1 → 5 and → out of the top 10).
  - LRU/LFU (Q3B-I/II).
  - The semaphore pseudocode (Q5D-II).
  - The rewrites there are long generic lists ("process scheduling, CPU utilization, … turnaround time formula, …") that pull in neighbouring slides.
- **Prompt adherence:** the prompt asked for 5–15 terms. Many rewrites list 15–25 terms, and several hit the 80-token limit.
- **Latency:** query p50 0.49 s → 1.48 s; one extra LLM call per question.

**Decision: not adopted.**
- Rule 1 passes.
- Rule 2 fails: overall MRR 0.638 is below 0.641, and Operating Systems recall@10 falls by 0.037, more than the 0.03 allowed.
- Rule 3, the generation run, is therefore not run.
- The code and config stay, off by default.

**Possible follow-ups (not started; each needs a new rule fixed in advance):**
- A shorter, stricter prompt, for example at most 6 terms and the single method being asked about (`rewrite-0.2`).
- Rewriting only for TCP/IP. This rule would be chosen after seeing these per-subject results, so it would need confirmation on data not used here.

## 5g. Stricter query rewriting: `retrieval-0.11-rewrite-short` (development, 2026-12-11)

**Change from §5f (one variable: a shorter rewrite):**
- Prompt `rewrite-0.2` asks for the one concept, method, rule, protocol or command the question asks about, plus its alternative names: at most 6 terms, with no general words.
- Code also keeps only the first 6 comma- or semicolon-separated terms (`rewriter.max_terms`).
- `num_predict` 60.
- **Correction to §5f:** `rewrite-0.1`'s examples ("EUI-64 interface ID", "default route ip route", "last usable IP address") were taken from the development misses it was then scored on. Its TCP/IP gain may be partly inflated. `rewrite-0.2` uses examples from outside the three courses.

**Decision rule, fixed before the run** (the same thresholds as §5f, against `retrieval-0.4` in §5e):
1. TCP/IP MRR above 0.581 and recall@10 above 0.606.
2. Overall MRR at least 0.641 and recall@10 at least 0.724. OOSAD and Operating Systems recall@10 no more than 0.03 below 0.792 and 0.762.
3. If 1 and 2 pass: one cold development generation run of route-1.1 with this retrieval. The exam score must be at least 59% (Claude's reading) and the probes refused at least 26/29.
4. The owner approves any default change. Development has now been used for both §5f and this run, so a pass here is weaker evidence than a first-time result.

**Result** (`reports/retrieval/20261211-005232-retrieval-0.11-rewrite-short`). Each cell shows `retrieval-0.4` / `0.10` / `0.11`:

| | MRR | Recall@10 | Hit@10 | Recall@20 |
|---|---|---|---|---|
| All (86) | **0.641** / 0.638 / 0.594 | 0.724 / **0.757** / 0.709 | 0.837 / **0.884** / 0.861 | 0.850 / 0.839 / **0.854** |
| OOSAD (27) | 0.590 / **0.660** / 0.616 | 0.792 / 0.779 / **0.826** | 0.889 / 0.926 / 0.926 | 0.875 / 0.855 / 0.879 |
| Operating Systems (33) | **0.729** / 0.655 / 0.607 | **0.762** / 0.725 / 0.692 | 0.879 / 0.849 / **0.909** | **0.912** / 0.861 / 0.889 |
| TCP/IP (26) | 0.581 / **0.594** / 0.554 | 0.606 / **0.773** / 0.610 | 0.731 / **0.885** / 0.731 | 0.745 / 0.794 / 0.785 |

- **What went wrong:**
  - The model filled the limit: 85 of 86 rewrites have exactly 6 terms.
  - It read "alternative names" as related methods, for example "LRU, LFU, optimal, Belady's, FIFO" for an LRU question, or "static route, RIP, OSPF, BGP, EIGRP" for a static-route question.
  - Neighbouring slides then outrank the right one. MRR falls in all three subjects.
- **TCP/IP's §5f gain mostly disappears** when the prompt examples come from outside the courses. Recall@10 is 0.773 under `rewrite-0.1` and 0.610 here. Because `rewrite-0.1`'s examples were taken from the development misses, part of that gain is likely an artefact.
- Query p50: 1.06 s.

**Decision: not adopted.** Rules 1 and 2 fail; overall MRR is 0.594.

**Conclusion for query rewriting with qwen3:8b:** the effect swings with the prompt wording, by ±0.16 recall@10 on TCP/IP. It trades one subject against another and never clears the rule. Further prompt variants would be tuning on the 86 development records. **This line is stopped.** The code stays, off by default, for a possible stronger model.

## 5h. Development baseline on `eval-all-v0.8` (`retrieval-0.4`, 2026-12-11)

The development split grew from 86 to 225 records (six more papers; 223 have relevant locations). This is the reference for every later retrieval experiment. Report: `reports/retrieval/20261211-023232-retrieval-0.4-dense-cpuq.md`.

| Subject | Records | Hit@5 | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|---|---|
| All | 223 | 0.812 | 0.742 | 0.648 | 0.608 |
| OOSAD | 61 | 0.902 | 0.852 | 0.663 | 0.677 |
| Operating Systems | 101 | 0.852 | 0.796 | 0.703 | 0.647 |
| TCP/IP | 61 | 0.656 | 0.543 | 0.541 | 0.474 |

- The overall figures match the 86-record baseline (MRR 0.641, recall@10 0.724), so that baseline was not an artefact of a small set.
- TCP/IP stays far behind the other two subjects (§5e).
- The exit rules in §5f and §5g used the 86-record figures; new experiments use this table.

## 5i. Chunking study: parent-child (small-to-big) retrieval (2026-12-13)

**Why:** every experiment so far kept one chunking strategy, `chunk-page-0.1` (one chunk per slide). Chunking is the main untried lever (§6 and the 2026-12-12 project review).

**What the corpus allows** (measured on corpus `b34c34a1e4e3`, 2,187 page chunks):
- Slides have one heading level, the slide title. Heading-level chunks are therefore the same as page chunks.
- A page holds a median of 55 words and 3 text elements (p90: 133 words, 8 elements). Paragraph-level chunks would be about 20 words each.
- Labels and metrics are page-level. If small chunks were ranked directly, several chunks of one page could fill the top-K slots, so a direct comparison with page chunks would not be fair.

The sound variant is therefore **parent-child (small-to-big)** retrieval:
- **Child chunks `child-0.1`:** each page chunk is cut at element boundaries into groups of 20–80 words. A group closes once it reaches 20 words, or before it would pass 80. A small last group joins the previous one if the result still fits.
  - Each child keeps the slide-title prefix and points to its page through `parent_id`.
  - Result: 3,147 children, a median of 37 words; 663 pages have more than one child (TCP/IP 1,509 children, OS 856, OOSAD 782).
  - The size was fixed before any run and is not swept.
- **Retriever `parent_child`** (`retrieval/retrievers.py`):
  - The children are searched with the retrieval-0.4 dense embedder (top 200 children).
  - Each page scores as its best child.
  - **Pages are returned.** Metrics, the answer model's context and citations are unchanged in kind.
- **Two configs, compared with §5h:**
  - `retrieval-0.12-parent-child`: the children only.
  - `retrieval-0.13-parent-child-rrf`: the parent ranking fused by RRF (k 60) with the ordinary page ranking.
- **Hypothesis:** a page that mixes topics, or a long OS page, is matched on the part that answers the question, instead of on an average of the whole page.
- **Risk:** a child loses the rest of its slide's context (for example a command whose meaning is in the line above), so short children may match the wrong slide.

**Decision rule, fixed before the run** (development v0.9, which is identical to the v0.8 development split; 223 records; against §5h):
1. **Gain:** overall MRR or recall@10 rises by at least 0.02 (MRR ≥ 0.668 or recall@10 ≥ 0.762), or TCP/IP MRR or recall@10 rises by at least 0.03 (MRR ≥ 0.571 or recall@10 ≥ 0.573).
2. **No real loss:** overall MRR and recall@10 at least 0.648 and 0.742, and no subject's recall@10 more than 0.03 below its §5h value (OOSAD 0.852, OS 0.796, TCP/IP 0.543).
3. If both configs pass, the one with the higher overall MRR goes forward.
4. Only then: one cold development generation run of route-1.1 with that retrieval. Its exam score (Claude's reading) must not be lower than the route-1.1 development baseline on v0.8 (being run 2026-12-13), and refused abstention probes must not fall.
5. Adoption as the default needs the owner's approval. Validation is used only to confirm, once; test and holdout are not used.

**Results** (development, 223 records, 2026-12-13; cold child cache):
- **Runtime:** the Ollama desktop app updated itself from 0.40.21 to **0.40.22** at 20:35, just before these runs, with the same embedding model digest `ac6da0dfba84`. The children were embedded and all queries ran on 0.40.22.
- **Control:** `retrieval-0.4` was rerun on 0.40.22 and reproduces §5h to three decimals (overall MRR 0.648, recall@10 0.742; every subject identical). The update therefore does not affect this comparison.
- **Reports:** `reports/retrieval/20261213-204233-retrieval-0.12-parent-child`, `-204648-retrieval-0.13-parent-child-rrf` and `-204914-retrieval-0.4-dense-cpuq` (the control).

| Config | All MRR | All R@10 | OOSAD R@10 | OS R@10 | TCP/IP MRR | TCP/IP R@10 | Hit@5 |
|---|---|---|---|---|---|---|---|
| `retrieval-0.4` (§5h, control) | 0.648 | 0.742 | 0.852 | 0.796 | 0.541 | 0.543 | 0.812 |
| **`retrieval-0.12-parent-child`** | **0.648** | **0.754** | 0.828 | 0.778 | **0.574** | **0.640** | 0.830 |
| `retrieval-0.13-parent-child-rrf` | 0.647 | 0.742 | 0.838 | 0.798 | 0.565 | 0.553 | 0.821 |

- **`retrieval-0.12` passes both rules:**
  - Gain: TCP/IP recall@10 rose by 0.097 and MRR by 0.033.
  - No real loss: overall MRR is equal and recall@10 rose; OOSAD (−0.024) and OS (−0.018) stay within 0.03.
- **`retrieval-0.13` fails the gain rule:** fusing with the page ranking cancels most of the TCP/IP gain.
- **Per record (0.12 against the control):**
  - TCP/IP recall@10 improved on 13 records and fell on none; MRR improved on 19 and fell on 6. The largest gains are NAT/PAT configuration questions (MAY2025 Q2A-I/II, SEPTEMBER2024 Q2A-I/II, from 0 to 1.0): the command lines match small children better than the whole slide.
  - OOSAD recall@10 fell on 5 records and improved on none. OS fell on 6 and improved on 2; its MRR improved on 12 and fell on 22. On short, single-topic slides the full page embeds better than its parts.
- **Cost:** embedding the 3,147 children once took 99 s (GPU). Query p50 was 483 ms against 467 ms, both on the CPU.
- **Reading:** the gain is concentrated in TCP/IP, the weakest subject, and it is broad there (no TCP/IP record lost recall@10). Overall MRR does not move. Pilot-sized; indicative only.

**Rule step 4: generation with `retrieval-0.12`** (`route-1.3-pc` = `route-1.1` with `retrieval-0.12` on both routes; development, `eval-all-v0.8`, 225 records; cold; Ollama 0.40.22; qwen3:8b `500a1f067a9f`; run 2026-12-13 21:00 – 2026-12-14 00:55). Report: `reports/generation/20261214-005518-route-1.3-pc`.

Scoring (Claude's reading, generation-design.md §4a rules, not blind to the run):
- 24 answers carried over from identical earlier answers;
- 17 cut-off answers were scored T automatically;
- 184 were read on 2026-12-14.

| Group | n | `route-1.1` (§3j) | `route-1.3-pc` |
|---|---|---|---|
| **All** | **225** | **56%** (C102 P48 W39 X17 T19) | **58%** (C106 P48 W37 X17 T17) |
| OOSAD | 61 | 83% | 84% |
| Operating Systems | 101 | 44% | 42% |
| TCP/IP | 63 | 49% | **59%** |
| calculation | 59 | 33% | 36% |
| fast / worked route | 121 / 104 | 70% / 40% | 69% / 44% |
| answer slide not in context | | 28 records, 27% | 24 records, 38% |

- **Other measures:** context recall 0.709 → 0.734; answers with a citation 89% → 91%; citation validity 0.997 (1 invalid citation); cut-off answers 19 → 17.
- **Per record:** 26 better and 21 worse (TCP/IP 11 better and 3 worse; OS 10 better and 14 worse; OOSAD 5 and 4).
- **Where OS lost:** mostly the 7-state process-model questions (MAY2023 and MAY2024 Q1). The model finds the 5-state slides and declines, so X stays at 17 overall, but more of the X are in OS (13 → 15).
- **Reading:**
  - The exam score is not lower (+2 points, within noise for 225 records).
  - The gain is in TCP/IP, where the retrieval gain was.
  - Pilot-sized; one reader, who also drafted the references.
- **Abstention probes** (development, 29 probes, cold, 2026-12-14; report `reports/abstention/20261214-174102-route-1.3-pc-probes`): **26 of 29 refused**, the same as `route-1.1` (26). The 3 missed are near-miss probes (OS 1, TCP/IP 2); OOSAD, off-course and other-subject probes were all refused.
- **Rule status:** steps 1–4 pass. Step 5 (adoption as the default) is the owner's decision; if adopted, validation is used once to confirm.
- **Owner decision (2026-12-14): adopted**, subject to one validation confirmation. The confirmation rule, fixed before the run:
  - `route-1.3-pc` cold on validation (`eval-all-v0.8`, 82 records, the same records as §3i of generation-design.md);
  - its exam score (Claude's reading) must not be below route-1.1's 56% on validation;
  - validation probes refused must be at least route-1.1's 13 of 15.
  - If either fails, the default goes back to `route-1.1`.
- **Validation confirmation (2026-12-14): passed, narrowly.**
  - Run: `route-1.3-pc` cold on validation, 82 records, Ollama 0.40.22.
  - Reports: `reports/generation/20261214-201526-route-1.3-pc` and `reports/abstention/20261214-201708-route-1.3-pc-probes`.
  - Scoring (Claude's reading, not blind to the run): 7 carried over, 7 cut off (T), 68 read.
  - Exam score: **56.1%** (C36 P20 W15 X4 T7) against route-1.1's 55.5% (C36 P19 W15 X7 T5; the route-0.2 validation answers, which check-0.2 left unchanged). Both round to 56%.
  - By subject, route-1.1 → route-1.3-pc: OOSAD 73% → 80%, OS 46% → 44%, TCP/IP 54% → 52%.
  - Per record: 14 better and 11 worse. Fewer declines (X 7 → 4) but more answers cut off at the token limit (T 5 → 7).
  - Probes: **13 of 15 refused**, equal to route-1.1. The 2 misses are TCP/IP (one near-miss, one other-subject).
  - **Reading:** the rule is met and the default stays `route-1.3-pc`. Validation shows no gain, though. The development gain was in TCP/IP (49% → 59%), and TCP/IP on validation is flat (one paper, 24 records). So the evidence for parent-child retrieval is "no worse on held-out data, better recall on development", not a measured improvement in answers.
  - Validation has now been used for four adoption decisions. Later claims need new papers (§6 of the project review plan).

**The 7-state questions** (analysis 2026-12-14; 20 OS records on the 5- and 7-state models):
- **No net loss here:** these records score 6 points in both runs. Most of the changes are W → X: answers that were wrong before are now declined, which scores the same. Two real losses (MAY2023 Q1B-I C → X, DECEMBER2024 Q1C P → X) are offset by two gains (DECEMBER2024 Q1B-V W → C, MAY2024 Q1B-II P → C). The small OS drop comes from other topics.
- **A vocabulary gap that neither retriever closes:** the slide with the 7-state diagram (`os_notes_02` slide 32) never says "7-state" or "seven". Its title is "Two Suspend States" and its caption is "Process State Transition Diagram with Suspend States". The term "7-state model" appears only on the exercise slides (36–37). So for "Draw and label the diagram of 7-State process model", slide 32 ranks 16th with `retrieval-0.4` and 19th with `retrieval-0.12`, outside the 8 slides the model sees, while the exercise slides and the 5-state slides fill the top. The model then sees only 5-state material and declines.
- **Possible fix, not started:** add the missing name as labelled, derived metadata (for example "Seven-State Process Model" on slide 32), or as a reviewed course glossary used for query expansion. Either is a corpus or retrieval change, so it needs the owner's approval and its own measured run. Planned in §5k.

## 5j. Hybrid re-check on the larger development set (planned 2026-12-13; run 2026-12-15, not adopted)

**Why:**
- Hybrid search (BM25 plus dense, RRF) lost to dense on the 17-record pilot (§5a, §5b). That was 17 records, where one record moves MRR by up to 0.06.
- §6 item 1 asked for a re-check on more data, with weighted RRF.
- The development split now has 223 labelled records.
- TCP/IP command-syntax questions (`ip nat inside source …`, `ipv6 address … eui-64`) are where exact lexical matching should help most. TCP/IP is the weakest subject (§5e, §5h).

**Configs** (`chunk-page-0.1`, same query as `retrieval-0.4`, parent context included; one variable each):

| Config | Retriever |
|---|---|
| `retrieval-0.14-bm25` | BM25 alone (k1 1.2, b 0.75). Reference only; not a candidate. |
| `retrieval-0.15-hybrid` | RRF (k 60, top 50 of each) of BM25 and the `retrieval-0.4` dense retriever (CPU queries), equal weights |
| `retrieval-0.16-hybrid-w` | The same with BM25 at weight **0.5**, fixed before the run and not swept. BM25 can then promote a slide only when dense also ranks it reasonably. |

- **Code:** `reciprocal_rank_fusion(weights=…)`, with a per-component `"weight"` in a hybrid config (default 1; test-first).
- **Runtime:** Ollama 0.40.22. The `retrieval-0.4` control on 0.40.22 reproduces §5h exactly (§5i).

**Decision rule, fixed before the run** (development v0.9, 223 records; against §5h, the same thresholds as §5i):
1. **Gain:** overall MRR ≥ 0.668 or recall@10 ≥ 0.762, or TCP/IP MRR ≥ 0.571 or recall@10 ≥ 0.573.
2. **No real loss:** overall MRR ≥ 0.648 and recall@10 ≥ 0.742, and no subject's recall@10 more than 0.03 below §5h (OOSAD 0.852, OS 0.796, TCP/IP 0.543).
3. If both hybrids pass, the one with the higher overall MRR goes forward.
4. **Interaction with §5i:** `retrieval-0.12-parent-child` has already passed, and its generation run is in progress.
   - If a hybrid also passes, the next step is one combined config: parent-child dense plus BM25 at the chosen weight. It is measured on development against both, with its rule written before that run.
   - Only one retrieval change at a time goes to a generation run.
5. Per-record wins and losses are inspected, TCP/IP command questions especially, as in §5i.
6. Adoption as the default needs the owner's approval. Validation, test and holdout are not used.

**Order:** BM25 alone needs no Ollama and can run at once. The two hybrid runs embed queries through Ollama, so they wait until the `route-1.3-pc` generation run has finished.

**Reference result, BM25 alone** (`reports/retrieval/20261213-233445-retrieval-0.14-bm25`; no decision rests on it):

| Scope | MRR | Recall@10 | Hit@5 |
|---|---|---|---|
| All | 0.403 | 0.534 | 0.592 |
| OOSAD | 0.421 | 0.555 | 0.607 |
| OS | 0.457 | 0.609 | 0.663 |
| TCP/IP | 0.296 | 0.390 | 0.459 |

- BM25 alone is far below dense: MRR 0.403 against 0.648.
- It still beats dense on recall@10 for some records, which is what a hybrid needs: 8 TCP/IP records, 5 OS and 1 OOSAD. On the others it is worse: 23, 34 and 28 records.
- The TCP/IP records it wins: MAY2024 Q1B and Q3A-III, MAY2025 Q1B, Q1C, Q3A-I, Q5B-I and Q5B-II, SEPTEMBER2024 Q1B.
- Whether RRF keeps these wins without the losses is what the two hybrid runs measure.

**Hybrid results** (2026-12-15, development v0.9, 223 records, Ollama 0.40.22; against §5h `retrieval-0.4`):
- Reports: `reports/retrieval/20261215-172626-retrieval-0.15-hybrid` and `reports/retrieval/20261215-172817-retrieval-0.16-hybrid-w`.

| Scope | Dense §5h MRR / R@10 | 0.15 equal weights | 0.16 BM25 at 0.5 |
|---|---|---|---|
| All | 0.648 / 0.742 | 0.544 / 0.670 | 0.567 / 0.716 |
| OOSAD | 0.663 / 0.852 | 0.593 / 0.697 | 0.633 / 0.735 |
| OS | 0.703 / 0.796 | 0.574 / 0.757 | 0.597 / 0.778 |
| TCP/IP | 0.541 / 0.543 | 0.443 / 0.501 | 0.451 / **0.593** |

- **Rule:** `retrieval-0.15` meets neither step. `retrieval-0.16` meets step 1 only through TCP/IP recall@10 (0.593 ≥ 0.573), and fails step 2 (overall MRR 0.567, recall@10 0.716, OOSAD 0.735). **Neither goes forward**, and no combined config is built.
- **Per record (recall@10, better / worse):** 0.15: OOSAD 1/17, OS 8/14, TCP/IP 10/18. 0.16: OOSAD 1/13, OS 10/10, TCP/IP 12/11.
- **Reading:** on 223 records the pilot's result holds. BM25 on these slides mostly promotes pages that share surface words (titles, repeated terms on exercise slides) and pushes down the slide the dense retriever ranked first, so MRR falls in every subject. Even at half weight, the TCP/IP recall gain comes with lower MRR there. The lexical wins listed above are real but too few, and RRF cannot keep them without the losses.
- **Not tried, not planned:** lower BM25 weights or BM25 only for TCP/IP. Either would be chosen after seeing these results, and the parent-child and glossary changes already reach most of the TCP/IP gap that BM25 targeted.

## 5k. Course glossary for search (planned and run 2026-12-14/15; glossary-0.1 rule not met, glossary-0.2 rule steps 1–4 met)

**Owner decisions (2026-12-14):** plan approved, including the 40-entry cap; the glossary file stays private (`data/processed/glossary/`, not committed, SHA-256 in every report); kow reviews every entry before any run.

**Why:**
- The 7-state analysis (§5i) found a pure vocabulary gap. Exam questions say "7-State process model", but the slide with the diagram (`os_notes_02` slide 32) is titled "Two Suspend States" and never uses that name. It ranks 16th–19th with both `retrieval-0.4` and `retrieval-0.12`, outside the 8 slides the answer model sees.
- Two earlier fixes for gaps like this failed:
  - **LLM query expansion** (`expand-0.1`, generation-design.md §3c) gave no gain. Without thinking, qwen3:8b does not know the 7-state model and invents states such as "Ready (blocked)", so the expansion points search the wrong way.
  - **LLM query rewriting** (§5f, §5g) lost on development.
- A **fixed, human-reviewed glossary** of alternative names avoids that failure mode. Nothing is generated at question time, every entry is checked once by the owner, and the same question always gives the same search.

**What a glossary entry is** (draft format, `glossary-0.1`):
- `id` and `subject_id`.
- `terms`: names that mean the same thing in this course, for example `["7-state process model", "seven-state process model", "two suspend states", "process state transition diagram with suspend states"]`.
- `grounding`: the slide location(s) where at least one of the terms appears word for word. Every entry must have one; an alias that nothing in the notes uses is not allowed.
- `origin`: `notes` (found by the sweep of the notes below) or `dev-gap` (found from a development question), with the record IDs in the second case.
- `reviewed_by` and the date: the owner (kow) checks every entry before any run.

**How the draft is built** (to keep it from being tuned to a few failed questions):
1. **From the notes, without looking at questions:**
   - acronyms the slides spell out (for example CFS and Completely Fair Scheduler, PAT and NAT overload, VLSM, EUI-64, DFD, ERD);
   - figure captions and slide titles that name the same model in different words.
2. **From development questions only:** a scan for question terms that never occur on the record's labelled slides, kept only where the notes support the mapping (the 7-state case is one).
3. Validation and test questions are not read for this.
4. A size cap fixed now: **at most 40 entries**.
5. The entry list is frozen before the retrieval run. A later edit is a new version (`glossary-0.2`) with its own run.

**How it is used: two options, the first one tried first:**

| | A. Query-side (proposed first) | B. Slide-side |
|---|---|---|
| Mechanism | If the search query contains a term of an entry (case-insensitive, whole words), the entry's other terms are appended to the **search query only** | The entry's terms are added as a marked "also known as" line to the **embedded text** of its grounding slides |
| Shown to the answer model or cited | No (search only, like the earlier query expansion) | No: the embedded text changes, but the evidence shown and cited stays the original slide text |
| Re-embedding | None | The page and child caches for the touched slides; a new chunk/index version |
| Effect on other questions | **None**: a question with no glossary term searches exactly as before | Every question can rank the labelled slides differently |
| Rollback | Remove the config key | Re-embed |

- **A is proposed first** because its effect is contained: records whose question contains no glossary term must give identical rankings, which is also a built-in correctness check. B is tried only if A fails and the gap is clearly on the slide side.
- **Config:** `retrieval-0.17-pc-glossary` = `retrieval-0.12-parent-child` plus `"query_glossary": {"version": "glossary-0.1", "path": …}`. The report records which entries fired for each record. Code is test-first: term matching (whole words, case, punctuation such as "7-state" and "7 state"), the append, and no change when no term matches.
- **Where the file lives:** the entries are short and name general course terms, but they are derived from the private notes. The proposal is to keep it under `data/processed/glossary/` (not committed) and to record its SHA-256 in every report, as with the datasets. Owner decision.

**Decision rule, fixed before any run** (development v0.9, 223 records; against `retrieval-0.12-parent-child`, the new default):
1. **Untouched records unchanged:** every record where no entry fires has an identical ranking (a correctness check, not a result).
2. **Gain on the touched records:** recall@10 over the touched records rises by at least 0.05, and more touched records improve than worsen on recall@10.
3. **No real loss:** overall MRR at least 0.648 and recall@10 at least 0.754; no subject's recall@10 below its `retrieval-0.12` value (OOSAD 0.828, OS 0.778, TCP/IP 0.640).
4. **Only then, generation:** one cold development run of `route-1.3-pc` with the glossary.
   - Answers that do not change carry their scores; the changed ones are read (Claude's reading).
   - The exam score must not be below `route-1.3-pc`'s 58% on development.
   - Development probes refused must stay at least 26 of 29. This matters here: an alias could pull a near-miss probe onto an on-topic slide and get it answered.
5. Adoption needs the owner's approval. Validation would then be used once to confirm. That would be its second use after the §5i confirmation, so any claim from it needs care.

**Cost:**
- Code: about 1–2 hours with tests.
- Glossary draft: about 1 hour (Claude), plus the owner's review.
- Retrieval run: about 5 minutes. Generation run: about 4 hours.

**Open decisions for the owner:**
- Approve the plan and the 40-entry cap.
- Whether the glossary file stays private (proposed) or is committed.
- Who reviews the entries (proposed: kow, once, before the run).

**Built (2026-12-14):**
- **Code** (removed from the code on 2026-12-23 (not adopted); the last commit with it is `6286fd1`; the private glossary files are kept): `retrieval/glossary.py` (`normalise`, `Glossary.expand`, `load_glossary`, `GlossaryRetriever`) and retriever type `glossary` in `build_retriever`, with `processed_root` for the private file. The retrieval report records, per record, the entries that fired and the terms added. 21 tests.
- **Loading enforces the rules:** it refuses an unreviewed entry, an entry with fewer than two terms, an empty or ungrounded `grounding` (no term found word for word on those slides), an unknown `origin`, a `dev-gap` entry without `prompted_by`, a duplicate id, more than 40 entries, or a version mismatch.
- **`glossary-0.1`:** 39 entries, frozen.
  - 8 `dev-gap` entries, each listing the records that prompted it: the 7-state model, IPv6 auto-config / EUI-64, route summarization, usable addresses, protocol data unit, behavioral state machine, ERD, default route.
  - 31 `notes` acronyms the slides spell out: OOSAD 13, OS 9, TCP/IP 9.
  - Reviewed and approved by kow on 2026-12-14. SHA-256 `eaefcd3465d8…`.
- **Config:** `configs/experiments/retrieval-0.17-pc-glossary.json`.
- **Next:** the development retrieval run against the rule above, once the §5i validation run has freed Ollama.

**Development retrieval run (2026-12-14):** `reports/retrieval/20261214-202239-retrieval-0.17-pc-glossary`, development v0.9, 223 records, against `20261213-204233-retrieval-0.12-parent-child`.

| Rule step | Result | Met? |
|---|---|---|
| 1. Untouched records unchanged | 163 untouched, 0 with a different ranking | yes |
| 2. Gain on touched records | 60 touched: recall@10 0.482 → 0.583 (+0.101); 19 better, 10 worse | yes |
| 3. Overall MRR / recall@10 | 0.648 → **0.688** / 0.754 → **0.781** | yes |
| 3. Subject recall@10 | OS 0.779 → 0.812, TCP/IP 0.640 → 0.687, **OOSAD 0.8275 → 0.8234** | **no** (OOSAD) |

- **Rule not met**, by a small OOSAD loss. Under the rule, no generation run follows.
- **Where it comes from:** entry `oosad-dfd` fires on 4 records and worsens 2 (MAY2025 Q3C and Q5G, recall@10 1.00 → 0.50) with none better. The added DFD terms pull other DFD slides above a required one.
- **Where it helps:**
  - `os-seven-state` fires on 20 records: 11 better and 2 worse. MAY2023 Q1A and MAY2024 Q1A reach the 7-state slide in the top 10 (0 → 1.00).
  - `tcpip-pdu` 3 better, 0 worse; `tcpip-ipv6-autoconfig` 2 better, 2 worse; `tcpip-vlsm` 1 better, 2 worse.
- **Gains by subject:** MRR OS 0.684 → 0.732, TCP/IP 0.574 → 0.623, OOSAD 0.664 → 0.680.
- **No change follows from this run.** A changed glossary (for example, without `oosad-dfd`) would be a new version, `glossary-0.2`, chosen after seeing these development results. It needs the owner's review and its own run against the same rule.

**`glossary-0.2` (2026-12-14):** `glossary-0.1` without `oosad-dfd`, on the owner's instruction after the run above; the other 38 entries are unchanged. SHA-256 `722ec34eebca…`. Config `configs/experiments/retrieval-0.18-pc-glossary2.json`. Report `reports/retrieval/20261214-203223-retrieval-0.18-pc-glossary2`.

| Rule step | Result | Met? |
|---|---|---|
| 1. Untouched records unchanged | 167 untouched, 0 with a different ranking | yes |
| 2. Gain on touched records | 56 touched: recall@10 0.445 → 0.571 (+0.126); 19 better, 8 worse | yes |
| 3. Overall MRR / recall@10 | 0.648 → **0.688** / 0.754 → **0.786** | yes |
| 3. Subject recall@10 | OOSAD 0.828 → 0.840, OS 0.779 → 0.812, TCP/IP 0.640 → 0.687 | yes |

- Steps 1–3 pass. The choice to drop `oosad-dfd` was made after seeing development results, so this gain is partly fitted to development; the generation run and a held-out check carry the real weight.
- **Next:** step 4, the development generation run, after the owner's go-ahead (it runs for hours).

**Step 4, generation (`route-1.4-pc-glossary2`, 2026-12-14/15):**
- Config `configs/experiments/route-1.4-pc-glossary2.json`: `route-1.3-pc` with `retrieval-0.18-pc-glossary2` on both routes (`gen-0.22-pc-glossary2` fast, `gen-0.23-think-long-pc-glossary2` worked).
- **Only the 56 touched records were run** (owner decision, to save about 3 hours). The other 167 have identical retrieval, so their `route-1.3-pc` answers and scores are carried over, as step 4 allows. The subset file is private (`data/evaluation/subsets/dev-v0.9-glossary2-touched.jsonl`).
- Cold, Ollama 0.40.22. Report `reports/generation/20261214-235110-route-1.4-pc-glossary2`.
- Scoring (Claude's reading, not blind to the run): 2 carried over (identical text), 8 cut off (T), 46 read.

| Development, 225 records | `route-1.3-pc` | `route-1.4-pc-glossary2` |
|---|---|---|
| **All** | 57.8% (C106 P48 W37 X17 T17) | **58.9%** (C107 P51 W37 X10 T20) |
| OOSAD (61) | 83.6% | 86.1% |
| OS (101) | 41.6% | 44.6% |
| TCP/IP (63) | 58.7% | 55.6% |
| The 56 touched records | 36.6% | 41.1% |

- Per record on the 56 touched: 14 better, 10 worse. False declines X fall 12 → 5, mostly on the 7-state questions (MAY2023 and MAY2024 Q1). Cut-offs T rise 5 → 8.
- **TCP/IP falls by 3 points.** Two of the three TCP/IP losses (SEPTEMBER2024 Q1B C → W, Q2A-I C → P) have unchanged recall@10. The slides reach the model in a different order, and the model gets the calculation or the wildcard wrong. The third (MAY2025 Q5A-I P → X) lost a relevant slide through `tcpip-arp`.
- **Probes (development, 29, cold):** `reports/abstention/20261215-172240-route-1.4-pc-glossary2-probes`: **26 of 29 refused**, the same as `route-1.3-pc`. Misses: OS 1, TCP/IP 2, all near-miss.
- **Rule status:** steps 1–4 pass (58.9% ≥ 57.8%; probes 26 ≥ 26). The gain is about 1 point on 225 records, within noise. It comes from OS and OOSAD, while TCP/IP drops. Step 5, adoption, is the owner's decision. Validation has already been used for four decisions (§5i), so a fifth confirmation there is weak evidence.
- **Owner decision (2026-12-15): not adopted yet.** The default stays `route-1.3-pc`. The gain is within noise and TCP/IP falls. Revisit with new exam papers as a fresh held-out set. Code, configs and the private glossary-0.2 stay in place.

## 5l. Holdout confirmation of parent-child search and glossary-0.2 (protocol fixed 2026-12-15, before any holdout run)

**Why:** two decisions rest on weak evidence.
- `route-1.3-pc` (parent-child, the default) beat `route-1.1` on development (58% vs 56%), but on validation only 56.1% vs 55.5% (§5i).
- `glossary-0.2` met its development rule (58.9% vs 57.8%), but TCP/IP fell, and the owner chose "not adopted yet" (§5k).

The **holdout split** (dataset-governance.md) exists to confirm changes that development has already chosen, once per change, under a protocol fixed before the run. It has not been used before.
- **Holdout v0.9:** 166 records (OS 82, TCP/IP 52, OOSAD 32). 159 have slide labels; 7 are insufficient_evidence. 61 are calculation records.

**Owner decision (2026-12-15):** search comparison first; then `route-1.3-pc` on the whole holdout; then `route-1.4-pc-glossary2` only on the records whose search results the glossary changes. `route-1.1` is not run on the holdout.

**Decision rules, fixed before any holdout run** (eval-all-v0.9 holdout; answers scored by Claude's reading):
- **A. Search** (159 labelled records; `retrieval-0.4-dense-cpuq`, `retrieval-0.12-parent-child`, `retrieval-0.18-pc-glossary2`):
  - **A1. Parent-child confirmed** if its overall MRR and recall@10 are each at least `retrieval-0.4`'s minus 0.02. This is a no-loss check, because parent-child is already adopted; the gain is reported.
  - **A2. Glossary search step passes** if all of these hold:
    - untouched records have identical rankings to `retrieval-0.12`;
    - over the touched records, recall@10 rises, and more records improve than worsen;
    - overall MRR and recall@10 are not below `retrieval-0.12`'s;
    - no subject's recall@10 is more than 0.03 below `retrieval-0.12`'s.
- **B. Answers** (cold, Ollama 0.40.22):
  - **B1. `route-1.3-pc`** on all 166 records. Reported as the default's first held-out score. There is no pass mark, because the adoption is already made. Comparison with `route-1.1`'s test score (55%) is noted as different papers.
  - **B2. `route-1.4-pc-glossary2`**, only if A2 passes, on the touched holdout records only. Untouched records carry over their B1 answers and scores, because their retrieval is identical. The glossary is recommended for adoption only if:
    - the combined score is at least `route-1.3-pc`'s on the holdout; and
    - TCP/IP is not lower by more than 5 points (the development concern).
  - **Probes:** the development result (26 of 29 refused) stands, because no glossary entry fires on any probe. There are no holdout probes.
- **Afterwards:** adoption stays the owner's decision. The holdout is not used again for these two changes, and nothing is tuned on it.

**Search results (2026-12-15):** holdout, 166 records, eval-all-v0.9.
- Reports: `reports/retrieval/20261215-212934-retrieval-0.4-dense-cpuq`, `20261215-213144-retrieval-0.12-parent-child` and `20261215-213357-retrieval-0.18-pc-glossary2`.

| Holdout | MRR | Recall@10 | OOSAD R@10 | OS R@10 | TCP/IP R@10 |
|---|---|---|---|---|---|
| `retrieval-0.4` dense | 0.558 | 0.662 | 0.593 | 0.804 | 0.480 |
| **`retrieval-0.12` parent-child** | 0.565 | **0.688** | 0.582 | 0.806 | **0.567** |
| `retrieval-0.18` glossary-0.2 | 0.558 | 0.699 | 0.582 | 0.821 | 0.580 |

- **A1 met: parent-child confirmed.** No loss; recall@10 +0.026 overall and +0.087 in TCP/IP. Per record (recall@10, better / worse): TCP/IP 13 / 1, OS 3 / 2, OOSAD 0 / 2. This is the development pattern: the gain is in TCP/IP.
- **A2 not met: glossary-0.2 is not confirmed.**
  - 41 records touched; the 125 untouched are identical.
  - On the touched records, recall@10 rises 0.495 → 0.541, but 6 records improve and 6 worsen (condition 2 needs more improving).
  - Overall MRR falls 0.565 → 0.558 (condition 3).
  - `tcpip-vlsm` fires on 12 records (1 better, 3 worse). `os-seven-state` helps (3 of 3 better).
- **Consequence under the protocol:** B2 (glossary answers) is not run. The glossary is not recommended for adoption; the default stays `route-1.3-pc`.

**Answers (B1, 2026-12-16):** `route-1.3-pc` on the 166 holdout records, cold, Ollama 0.40.22.
- Report: `reports/generation/20261216-011307-route-1.3-pc`.
- Runtime: 3 h 39 min.
- **Held-out score of the default: 52.1%** (Claude's reading; 62 C, 49 P, 31 W, 6 X, 18 T).
- Breakdown and comparison: generation-design.md §3k.
- There is no pass mark for B1 (see above). B2 was not run (A2 failed).
- **Outcome:** parent-child search stays the default, confirmed by A1. glossary-0.2 is not recommended. The holdout is now used up for these two decisions.

## 6. Next experiments (one variable each, development split)

> Closed 2026-12-23: search work stopped. Kept as the list from Phase 3.

1. **Default chosen: dense** (`retrieval-0.2-dense`, owner decision 2026-12-07). Re-check hybrid with weighted RRF once the dataset has more questions, and only on development data.
2. **Label more questions (Step A).** This is the biggest lever for trustworthy comparisons. The validation split is still empty.
3. **Query handling for long parent contexts.** For example, weight the subquestion text above the context.
4. **Ingestion: map Symbol-font private-use arrows to `→`.** This needs a `pptx` format version bump.
5. **Optional reranking:** Qwen3-Reranker-0.6B tested in §5c and not adopted. Revisit only with a larger reranker and hardware that can hold it next to the answer model.
