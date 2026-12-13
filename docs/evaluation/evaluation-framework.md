# Evaluation Framework

**Status:** Draft for review (Phase 0) · **Last updated:** 2026-12-07

Each stage is evaluated separately before end-to-end scores are trusted. Dataset rules are in [dataset-governance.md](dataset-governance.md).

## 1. Stages and metrics

| Stage | What is measured | How | Needs |
|---|---|---|---|
| Extraction | Text coverage per page; duplicate/garbled rate; tables kept as structure; count of unextracted visuals | Ingestion report + manual spot-check of ~10 pages per subject (incl. known problem pages) | Corpus only |
| Chunking | Chunk size distribution; split tables/lists; provenance completeness (100% required) | Automated checks + spot-check | Corpus only |
| Retrieval | Recall@5/10/20, Hit@K, MRR, nDCG@10, latency | Retrieved chunks vs `relevant_locations` (a chunk is relevant if it covers a labelled page) | Step A labels |
| Reranking (optional) | Change in the retrieval metrics above vs added latency | Same | Step A labels |
| Generation | Correctness, completeness, faithfulness, syllabus alignment, clarity (rubric 0–2 each) | Human rubric against reference answer + key points | Step B answers |
| Citations | Citation validity (resolves to supplied chunk), citation precision (cited chunk supports the claim), coverage | Automated validity + human support check | Step B |
| Abstention | Correct refusal on `insufficient_evidence` records; false refusals on answerable ones | Automated label + human check | Both |
| Performance | P50/P95 latency, TTFT, tokens/s, peak RAM/VRAM, error rate | Benchmark script with hardware info recorded | — |

## 2. Relevance definition

A retrieved chunk counts as **relevant** if its `source_id` matches and its `pages` overlap a `relevant_locations` entry. Graded relevance (2/1) feeds nDCG. Recall@K is computed at the **page level** (share of required pages covered by the top K chunks); the other metrics are computed over ranked chunks. With the current one-chunk-per-page strategy the two levels coincide except for split pages. If a strategy with multi-page chunks is tested, add page-level ranking (deduplicated pages in rank order) before comparing. Exact definitions: [retrieval-design.md §4](../design/retrieval-design.md#4-metric-definitions).

## 3. Experiment protocol

1. Fix the dataset version and split.
2. Run the baseline and record its full config ([system-architecture.md §5](../architecture/system-architecture.md#5-versioning-and-reproducibility)).
3. Change **one** variable.
4. Re-run on the same data. Compare, and **inspect per-question wins and losses**, not only averages.
5. Save the results. Retrieval experiments write `reports/retrieval/<timestamp>-<config_version>.{json,md}`, which hold the config, metrics and per-question results. Interpretation goes into [retrieval-design.md §5](../design/retrieval-design.md#5-results-eval-all-v02-development-split-17-records-corpus-5c9e1a59c3de) and the progress log.

The first baselines are BM25 (lexical) and one dense embedder, both on slide/page chunks.

## 4. LLM-as-judge

It may be used for triage only, after calibration against at least 20 human-rated answers, with the rubric, model and prompt recorded. Human scores are reported separately and remain the authority on academic correctness. A hosted judge model would send course content off-machine, so it requires explicit approval.

A local judge (qwen3:8b; key-point correctness and faithfulness) is designed in [judge-design.md](../design/judge-design.md), with its calibration split and decision rule. The owner approved it on 2026-12-13; it is not yet implemented.

### 4a. Calibrating answer scores against the owner

Claude's C/P/W/X scores (`evaluation/answer_scores.py`) are a reading, not ground truth. They are checked with a blind sample scored by the owner, using `scripts/calibration_sheet.py` and `evaluation/calibration.py`.

1. `make`:
   - samples answers Claude has already scored, stratified by Claude's code and shuffled from a fixed seed;
   - samples identical answers to the same record only once, and leaves out T (cut off, scored automatically);
   - writes `reports/calibration/<name>/sheet.docx`, which shows no codes, runs or routes, and `key.json`, which holds Claude's codes.
2. The owner types one code per item in the sheet, without seeing the key.
3. `compare` reports, with the owner as the reference:
   - exact agreement;
   - agreement on the score value (C = 1, P = 0.5, W/X = 0);
   - Cohen's kappa;
   - a confusion table and the list of disagreements.

**Target** (accuracy-strategy.md S1): 80% or more agreement on at least 20 answers. Below that, Claude's readings are reported as indicative only, and the disagreements show which code boundaries to tighten.

**First check, `val-2026-12-10`** (24 validation answers, from `gen-0.6` and `route-0.2`):
- Exact agreement 79% (19/24), Cohen's kappa 0.71: one answer short of the target.
- All 5 disagreements are Claude being one step stricter than the owner: C → P twice, P → W three times. Claude was never more lenient, and every X agreed.
- Effect on the validation comparison: with the owner's codes, `gen-0.6` gains at most about 3 points and `route-0.2` at least 1. The adoption of `route-0.2` stands.

**Scoring rules adopted from it (owner decision 2026-12-10)**, for Claude's scoring from now on. Past score files are not changed, so earlier comparisons stay consistent.
1. **P, not W,** when the answer shows the right method or contains a correct key point, even if the final result is wrong or the answer addresses a neighbouring part of the question.
2. **C, not P,** when the answer covers the key points correctly but elaborates thinly (named rather than discussed) or omits a minor detail such as identifiers.

Repeat the check (another 20 or more answers) after the next scored runs, to confirm 80% or more under these rules. **Second check, `test-2026-12-10`** (24 test answers, `route-1.1`): 83% exact, kappa 0.78, so the target is met. Claude was still never more lenient than the owner. The owner's codes are a second reading, not ground truth; they are reported alongside Claude's, not instead of them.

### 4b. Final held-out test run: protocol (fixed 2026-12-10, before any test answer was generated)

The test split is used **once**, to report the result of the configuration chosen on development and validation. Nothing is tuned on it.

- **Configuration, frozen:**
  - generation `configs/generation.json` = `route-1.1` (routing `route-1.0` plus the abstention check `check-0.2`);
  - retrieval `retrieval-0.4-dense-cpuq`;
  - qwen3:8b on Ollama 0.40.21 with flash attention and the q8 KV cache;
  - corpus `b34c34a1e4e3`.

  The git commit is recorded in the result.
- **Data:**
  - Test papers UCCD2003_MAY2026, UCCD2103_DECEMBER2025 and UCCN2243_MAY2026, prepared like validation: Claude transcribes the questions, labels the relevant slides and drafts reference answers from the cited slides only; the owner reviews and verifies every record.
  - Exact repeats of development or validation questions are excluded with the owner's approval (dataset-governance.md §4). The result is built as dataset `eval-all-v0.7`.
  - The 6 test abstention probes (`probes.jsonl`, verified).
- **Runs**, once each, cold, in this order:
  1. `eval_retrieval.py --split test --allow-test`;
  2. `eval_generation.py --split test --allow-test --cold`;
  3. `eval_abstention.py --split test --allow-test --cold`.

  A run that fails for a technical reason (crash, Ollama down) may be repeated unchanged; the failure is reported.
- **Scoring:** Claude's reading with the adopted rules (§4a): C / P / W / X / T, score = (C + P/2) / n.
  - The owner also scores a blind, stratified sample of 24 test answers (`scripts/calibration_sheet.py`).
  - The headline reports both numbers, and their agreement, separately.
- **Reported:**
  - score overall, by subject and by question type;
  - abstentions: correct and false on exam records, missed on probes;
  - retrieval: MRR, recall@10, hit@10;
  - latency p50 and max.

  Development (59.3%) and validation (55.5%) are shown for context only. Pilot-sized: indicative, not statistically strong.
- **Result (2026-12-10):** test 55.1% (Claude's reading). Probes: 5 of 6 refused. Retrieval MRR 0.579, recall@10 0.691. Details in [generation-design.md §3h](../design/generation-design.md). The owner's blind sample (`reports/calibration/test-2026-12-10`): exact agreement 83%, kappa 0.78. 3 of the 4 disagreements are owner P vs Claude W. The fourth is a code-definition case: a correct decline of an insufficient-evidence record.
- **After the run:** no configuration change is justified by test results. Any later change needs new held-out questions to be evaluated fairly. Failures found on test are reported, not fixed against the test set.

## 5. Reporting integrity

- Pilot results are labelled **indicative** and include the sample size.
- Regressions and failures are reported alongside improvements.
- The `test` split is run only for milestone reports.
