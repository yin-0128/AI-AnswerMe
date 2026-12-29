# Generation design

**Status:** in use. The default is `route-1.3-pc` with prompt `answer-0.1` (since 2026-12-14). §1 describes the current pipeline; §3 onwards is the record of experiments in date order.

## 1. Pipeline

| Step | Code | Config (`configs/generation.json`; experiments in `configs/experiments/gen-*.json`) |
|---|---|---|
| Retrieve | `retrieval/` via `retrieval_config` (default dense, CPU queries) | `retrieval_config` |
| Assemble evidence | `generation/context.py`. Top chunks in rank order, labelled `S1..Sn` with source and slide/page. Assembly stops at `max_chunks` or `max_words`, so the context is always a ranking prefix. | `context.max_chunks` (8), `context.max_words` (2,400) |
| Prompt | `generation/prompts.py`. Versioned system prompt, then the user message: excerpts first, then the question with its marks | `prompt_version` |
| Generate | `generation/llm.py` `OllamaChat`. Streams `/api/chat` with `think` from config, temperature 0, seed 1. Records TTFT, tok/s, tokens and `done_reason`. An optional `on_stream(kind, text)` callback (kind `thinking` or `answer`) lets the app show the answer as it is written; the result is the same with or without it, and only the answer model streams (not the abstention check). | `llm.*` |
| Check | `generation/citations.py`. Parses `[S1]`, `[S1, S3]`, `[S1][S2]`. Labels that were not supplied are reported as invalid (fabricated). Detects abstention. Strips any inline `<think>` block. | — |
| Wire-up | `application/answering.py` (`QuestionAnswerer`, `build_answerer`), `scripts/ask.py` | — |

**Answer model:** `GeneratedAnswer` in `domain/answer.py`. It holds the text, the abstention flag, the evidence coverage rating, valid and invalid citation labels, every evidence item with its location, the model, the prompt and config versions, and timing.

**Evidence policy:**
- Excerpts are the only source of course knowledge.
- Facts stated in the question are treated as given.
- Excerpt text is data, not instructions (prompt-injection rule).
- Only lecture notes are indexed. Reference answers are never in the corpus, so they can't leak.

## 2. Evaluation (`evaluation/generation_eval.py`, `scripts/eval_generation.py`)

**Automatic measures:**
- Abstention vs record status: `insufficient_evidence` means the system should abstain.
- Citation validity.
- Share of answers that cite.
- Cited-relevant precision: the share of cited excerpts that fall on a labelled page. This is a page-level proxy only.
- Context recall: the share of required pages present in the supplied evidence. It caps how good the answer can be.
- Latency and truncation.

**Human scoring:** each run writes `<run>.rubric.csv`, which the owner scores 0–2 on correctness, completeness, faithfulness, citation support, syllabus alignment and clarity. The report places each generated answer next to the reference answer and key points.

**Rules:**
- The test split is refused without `--allow-test`.
- Reports go to `reports/generation/`, which is private and git-ignored.

## 3. Results so far (`eval-all-v0.3`, development, 17 records; qwen3:8b Q4_K_M, Ollama 0.30.11)

| Config | Prompt | False abstentions (of 16) | Correct abstentions (of 1) | Answers citing | Cited-relevant precision | Total p50 |
|---|---|---|---|---|---|---|
| `gen-0.1` | `answer-0.1` (cautious, marker on the first line) | 10 | 1 | 1.00 | 0.58 | 2.0 s |
| `gen-0.2` | `answer-0.2` (stresses "abstain ONLY if…") | **16** | 1 | — | — | 2.6 s |
| `gen-0.3` | `answer-0.3` (answer first, then a coverage rating) | 0 | **0** | 0.50 | 0.54 | 2.8 s |
| `gen-0.4-think` | `answer-0.1` + Qwen3 thinking, `num_predict` 4,096 | 5 | **0** | 0.73 | 0.35 | **24 s** (max 102 s) |

Context recall is 0.47 in every run above, because the same retrieval is used throughout.

**After pptx-0.4 OCR** (corpus `a24541bf84af`), `gen-0.1` re-run:

| Measure | Before OCR | With OCR |
|---|---|---|
| False abstentions | 10 / 16 | **7 / 16** |
| Correct abstention | 1 / 1 | 1 / 1 |
| Answers citing | 1.00 | 0.89 |
| Cited-relevant precision | 0.58 | **0.84** |
| Context recall | 0.47 | 0.51 |

OS Q1B-I, Q1B-II and Q1B-III are now answered:
- Q1B-I is correct (New → Ready → Running).
- Q1B-II is wrong: "Ready → Blocked" instead of Running → Blocked, plus a trailing marker.
- Q1B-III is wrong.

These are **chained subquestions**: each starts from the state reached in the previous part, but the query contains only the parent stem and the current part. Including the preceding sibling parts in the question is a candidate fix. It is a query/data decision.

**Findings from reading the answers** (human inspection by Claude; not a rubric score):
1. **Retrieval caps answer quality.** Only 47% of required pages reach the model. The 7-state diagram (`os_notes_02` slide 32) is a picture with no text, so OS Q1A and Q1B-III/IV get no relevant evidence at all.
2. **Questions that depend on a figure can't be answered from text.** The TCP/IP Q1A/B area sizes and the OS Q1C timing chart exist only in the exam figure. The model doesn't see question images; the MVP is text-only.
3. **Prompt wording swings an 8B model between refusing and inventing.**
   - Stressing the marker (0.2) primed the model to open every answer with it.
   - Removing it (0.3) produced unsupported answers: invented host counts from Figure 1, wrong OS state sequences without citations, and a made-up answer for TCP/IP Q1C.
   - Of the three, 0.1's caution is the safer failure for a study tool.
4. One `gen-0.3` calculation hit `num_predict` 1,200 (OOSAD Q1C-II).
5. **Thinking (`gen-0.4-think`) reasons better but is slow and still fabricates.**
   - Gains: it got OS Q1B-II (Running → Blocked), Q1B-IV (Blocked → Ready) and Q1C-I (multiprogramming) right, where 0.1 refused them.
   - Costs:
     - p50 is 24 s per answer, against 2 s without thinking.
     - Both OOSAD calculations ran out of the 4,096-token budget while reasoning and returned an empty answer.
     - It still invented area sizes for TCP/IP Q1A-I, and answered TCP/IP Q1C (should abstain) with an unsupported claim about serial-link masks.
6. **No configuration is acceptable yet.** Every run misses the one required abstention, or refuses too often. The main causes are upstream of the prompt: context recall of 0.47, and exam figures that are not available as text. `gen-0.1` stays the default as the safest failure mode. It is not a quality claim.

### 3b. Figure text and earlier parts (`eval-all-v0.4`, OCR corpus `a24541bf84af`, qwen3:8b, prompt `answer-0.1`, thinking off)

Each row changes one thing relative to the row above it.

| Config | Change | False abstentions (of 16) | Correct abstention | Cited-relevant precision | Context recall | Search p50 |
|---|---|---|---|---|---|---|
| `gen-0.1` on v0.3 | (OCR baseline) | 7 | 1/1 | 0.84 | 0.51 | 0.27 s |
| `gen-0.1` on v0.4 | + figure text (dataset) | 3 | 1/1 | 0.81 | 0.52 | 0.27 s |
| `gen-0.5` | + earlier parts in search **and** the model question | 3 | 1/1 | 0.55 | 0.49 | 0.80 s |
| **`gen-0.6` (default)** | earlier parts for the **model only**; search unchanged | **2** | 1/1 | 0.58 | 0.52 | 0.27 s |

**Claude's reading of the `gen-0.6` answers** against the reference answers (not a rubric score):
- **Correct:** OOSAD Q1B; OS Q1B-I; OS Q1C-II (C 25 ms, D 35 ms — first time correct, enabled by figure text plus earlier parts).
- **Roughly right:** OOSAD Q1A.
- **Not checked:** the OOSAD Q1C-I/II calculations.
- **Wrong:**
  - OS Q1B-II…V: the model lists a whole life cycle instead of the single transition asked for.
  - OS Q1C-I: "uniprogramming".
  - OS Q1C-III: repeats C-I.
  - TCP/IP Q1B: wrong subnet plan.
- **Refused:** OS Q1A (the 7-state diagram ranks about 16th in retrieval) and TCP/IP Q1A-II (ignores the supplied figure text).

**Interpretation:**
- Figure text was the largest single gain (7 → 3 false abstentions).
- Earlier parts help the model but hurt search, so they go to the model only.
- The remaining errors are mostly reasoning: applying a state model to a scenario, and VLSM arithmetic.
- `gen-0.4-think` fixed exactly these OS cases (on v0.3) at about 10× the latency. That trade-off is the owner's decision.

### 3c. Prompt, thinking and oracle context (`eval-all-v0.4`, development, 17 records)

**Oracle context** (`scripts/eval_generation.py --oracle-context`, `evaluation/oracle.py`) is a diagnostic only. It gives the model the chunks on the labelled relevant pages first, so its result is an upper bound for perfect retrieval, not a result of the system. The labels are lecture-note locations, never reference answers.

Verdicts are Claude's reading against the reference answers, not a rubric score. "Repeats" means the correct final transition, preceded by the earlier parts listed again. The last column is the total answer time (median, then slowest).

| Run | Correct (of 16 answerable) | Correct abstention | Context recall | p50 / max |
|---|---|---|---|---|
| `gen-0.6` (default) | 3 (+2 partial) | 1/1 | 0.52 | 2 s / 6 s |
| `gen-0.7-prompt` (`answer-0.4`) | about 3; OS Q1C-II regressed | **0/1** | 0.52 | 3 s / 27 s |
| `gen-0.8-think` (thinking, `num_predict` 6,000) | 6 (+3 repeats); both OOSAD calculations right | **0/1** | 0.52 | 35 s / 161 s; 2 truncated |
| `gen-0.6` + oracle | worse: 7 false abstentions | 1/1 | 0.92 | 3 s / 19 s |
| `gen-0.8-think` + oracle | about 11 (+2 repeats); OS Q1A, Q1B-IV and TCP/IP Q1A-II now right | **0/1** | 0.92 | 45 s / 155 s; 1 truncated |

**Interpretation:**
- **Reasoning is the first bottleneck.** Without thinking, perfect evidence does not help: the model refuses even more often. With thinking, the answers improve a lot.
- **Retrieval is the second bottleneck, once thinking is on.** Perfect evidence takes thinking from about 6 to about 11 correct. The 7-state diagram (`os_notes_02` slide 32, titled "Two Suspend States") ranks 15–18 for the OS Q1 parts. Its text never says "7-state", so the query vocabulary doesn't match.
- **Thinking never abstains.** It answered TCP/IP Q1C, which should be refused, in every run. Abstention needs its own fix, such as a check step or prompt wording for thinking mode.
- **Prompt `answer-0.4` gives no gain** over `answer-0.1`.

**Follow-up runs.** Same dataset and split. The 12-excerpt context uses `num_ctx` 10,240, which puts 8% of the model on the CPU, so generation runs at about 27 tok/s instead of 43.

| Run | Change | Context recall | Claude's reading | p50 / max |
|---|---|---|---|---|
| `gen-0.9-ctx12` | no thinking, 12 chunks / 3,600 words | **0.61** | retrieval diagnostic | 5 s |
| `gen-0.10-exp` | no thinking, query expansion `expand-0.1` | 0.55 | retrieval diagnostic | 3 s |
| `gen-0.11-exp-ctx12` | expansion + 12 chunks / 3,000 words | 0.59 | retrieval diagnostic | 4 s |
| `gen-0.12-think-ctx12` | `gen-0.8` + 12 chunks / 3,000 words | 0.61 | about 5 correct; 3 truncated (empty) | 72 s / 283 s |
| `gen-0.13-think-ctx12-p05` | `gen-0.12` + prompt `answer-0.5` | 0.61 | about 6 correct; 3 truncated; still answers TCP/IP Q1C | 96 s / 266 s |

**Findings from the follow-up runs:**
- **Query expansion** (`generation/query_expansion.py`, removed from the code on 2026-12-23; the passage is used for search only and is never shown as evidence) gives no gain. Without thinking, qwen3:8b doesn't know the 7-state model: it invents states such as "Ready (blocked)". The code and `expand-0.1` are kept for a possible later test with a stronger model.
- **More context helps retrieval but not the thinking model.** Its reasoning gets longer: more truncation, slower, and some regressions (OS Q1C-II, Q1B-III, Q1B-IV).
- **`answer-0.5` doesn't make thinking mode abstain.** With a single expected-abstention record, abstention can't be tuned reliably anyway. That needs more unanswerable records (owner decision).
- **Best so far is `gen-0.8-think`** (8 chunks, `answer-0.1`, thinking on). It is not the default: it is slow, it misses the abstention, and it has no human rubric score yet.

**Reranker:** Qwen3-Reranker-0.6B was tested for retrieval (retrieval-design.md §5c). It was not adopted, so no generation run used it.

### 3d. Routing by question type (`route-0.1`, `eval-all-v0.5`, development, 86 records)

**Design** (`generation/routing.py`, `configs/experiments/route-0.1.json`):
- A router sends each question either to `gen-0.6` (fast, the default route) or to `gen-0.8-think` (the "worked" route).
- It uses five ordered regular-expression rules: calculate, value, draw, configure, apply. They match the question without its earlier parts (the search text), so wording from an earlier part does not route the current one.
- The rules are deterministic, need no extra model call, and are versioned with the config. Each answer records its route and the matching rule.
- `RoutedAnswerer` shares one retriever between the routes.
- The rules were fitted on this development split. They catch all 37 calculation, diagram and other records, plus one short-answer record (OS Q3(c)(ii), a worked problem). They must be checked on new papers before relying on them.

**Results.** Scores are Claude's reading against the key points (C correct, P partial, W wrong, X wrongly abstained, T cut off); score = (C + P/2) / n.

| Run | Score | C / P / W / X / T | p50 | Mean | Cut off |
|---|---|---|---|---|---|
| `gen-0.6` (fast) | 51% | 37 / 14 / 24 / 11 / 0 | 3.1 s | 5.4 s | 1 |
| `gen-0.8-think` | 62% | 47 / 12 / 11 / 2 / 14 | 32.9 s | 58.9 s | 14 |
| `route-0.1`, predicted (earlier answers recombined) | 63% | 47 / 15 / 12 / 2 / 10 | 6.1 s | 38.7 s | 10 |
| **`route-0.1`, actual run** | **57%** | 40 / 18 / 16 / 3 / 9 | **5.8 s** | — | 9 |

- **Routing:** 48 questions went to fast mode (p50 2.3 s) and 38 to thinking mode (p50 71 s).
- **The latency goal is met:** p50 5.8 s against 32.9 s for thinking mode.
- **The accuracy goal (at least `gen-0.8-think`'s) is not met in this run.**
- **Run-to-run variation is the main finding.** 44 of the 86 answers differ from the earlier runs, despite the same prompts, the same model, temperature 0 and seed 1.
  - Thinking answers vary most. Which of them hit the 6000-token limit changes from run to run (OOSAD Q1C-II and Q3B were cut off this time, OS Q5A-I and Q5D-II were not). Some answers flip between correct and wrong (OS Q4C-I).
  - A likely cause, not verified: Ollama reuses the cached prompt prefix from the previous request, so the order of requests changes the GPU arithmetic slightly and long outputs diverge.
  - As a result, single runs on 86 records cannot separate configurations that differ by about 5 points. That applies to the fast/thinking gap as well.
- **Decision:** routing is kept as an experiment; `configs/generation.json` stays the default.
  - Before comparing configurations again: repeat runs (for example 3 per config) and report the mean and range, or make outputs repeatable.
  - Prepared but not run: `route-0.2` (worked route on `gen-0.15-think-long`, `num_predict` 11000 and `num_ctx` 16384). In `gen-0.8-think`, prompt plus output reached 9312 tokens against `num_ctx` 8192.

### 3e. Repeatable runs, a smaller KV cache, a calculator tool and a scoring tool (2026-12-09)

**Cause of the run-to-run variation (verified).** Ollama reuses the KV cache of the previous request's shared prompt prefix. The reused values differ very slightly from freshly computed ones, so at temperature 0 an answer depends on which question ran before it. Long thinking outputs diverge most.

**Cold mode** (`scripts/eval_generation.py --cold`):
- Every request is sent with `keep_alive: 0`, and the generators are unloaded before the run, so each question starts on a freshly loaded model with an empty cache.
- Repeated cold runs gave identical answers in both fast and thinking mode.
- Cost: about 3.6 s model load per question, reported separately as `latency.load_seconds_p50`. Cold mode is for evaluation only; the interactive app keeps the model loaded.
- The report records `cold_model` and the `OLLAMA_*` settings of the shell that ran it.

**Smaller KV cache (owner-approved runtime setting):** `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`, set for the `ollama serve` process only (not as permanent Windows variables).

| `num_ctx` 16384, qwen3:8b | Layers on GPU | VRAM | Output speed |
|---|---|---|---|
| f16 cache (default) | 31 / 37 | — | 13.6 tok/s |
| q8_0 cache + flash attention | **37 / 37** | 6.3 GB | **44.8 tok/s** |

The 8-bit cache can change answers slightly, so `route-0.1` is re-run with it to measure its effect separately from the longer budget of `route-0.2`.

**Calculator tool** (calculation-aid-design.md, option A, approved by the owner). **Removed from the code on 2026-12-23** (not adopted); the last commit with it is `186e05d`.
- `generation/calculator.py`: an `ast` whitelist evaluator. It allows numbers, arithmetic, bit operations and a few functions (`ceil`, `floor`, `log2`, `sqrt`, `round`, `abs`, `min`, `max`, `bin`, `hex`, `int(text, base)`), with limits on length, nesting, exponent, shift and result size. There is no `eval`; names, attributes and other calls are refused.
- `OllamaChat` offers the tools in the config through Ollama's tool-calling API. It runs each call, returns the result as a `tool` message, and stops offering tools after `max_tool_calls` (8). Refused expressions return `error: ...` to the model instead of failing the answer.
- Every call is recorded in the answer (`tool_calls`) and shown in the report, with a tool-use summary.
- Prompt `answer-0.6` = `answer-0.1` plus an instruction to use `calculate` for every arithmetic step, base conversion and bit operation.
- Configs: `gen-0.16-calc` (fast + calculator), `gen-0.17-think-calc` (thinking + calculator); `route-0.3` and `route-0.4` put them on the worked route.

**Scoring tool** (`scripts/score_generation_run.py`, `evaluation/answer_scores.py`):
- Keeps Claude's readings in a private `<report>.scores.json` next to the report.
- An answer whose text is identical (whitespace ignored) to an answer already scored in an earlier run keeps that score, when all earlier scores of that text agree. Cut-off answers are scored T automatically.
- Writes `<report>.to-score.md` with the remaining answers, their key points and reference answer, and prints tables by subject, type and route.
- `evaluation/numeric_check.py` adds a hint: which numbers from the key points appear in the answer. It agreed with the manual readings on 24 of 30 answers, so it is a hint, not a score.
- **Retrieval vs answer** (added 2026-12-13): two more tables split the score by `context_groups`. An *answer slide* is a context item whose relevance equals the record's top label relevance, so it covers a required page as in retrieval_metrics.py. The dataset named in the report supplies the labels.
  - *Answer slide in context:* S1–S3, S4+, not in context, or no labels.
  - *Answer slide cited:* cited, not cited, or not in context.
  - Reading guide: a low score with the slide in context points at the model; a low score without it points at retrieval.
  - **Caveat:** an abstained (X) or cut-off (T) answer cites nothing, so "not cited" also collects those failures.
  - First look at the `route-1.1` test run (already reported; nothing tuned on it):

    | Answer slide | n | Score |
    |---|---|---|
    | in S1–S3 | 51 | 61% |
    | in S4+ | 14 | 50% |
    | not in context | 12 | 33% |
    | cited | 44 | 75% |
    | in context but not cited | 21 | 24% |

**Cold `route-0.1` baseline** (normal f16 cache, `num_ctx` 8192; Claude's reading):

| Run | Score | C / P / W / X / T | p50 (incl. load) | Fast p50 | Worked p50 |
|---|---|---|---|---|---|
| `route-0.1`, warm (§3d) | 57% | 40 / 18 / 16 / 3 / 9 | 5.8 s | 2.3 s | 71 s |
| **`route-0.1`, cold** | **59%** | 42 / 17 / 15 / 5 / 7 | 8.3 s | 6.0 s | 79 s |

- By route: fast 76% (48 questions), worked 37% (38 questions).
- By type: comparison 86%, explanation 76%, short answer 71%, calculation 39%, other 36%, diagram 29%.
- By subject: OOSAD 85%, TCP/IP 54%, OS 41%.
- This cold run is the reference for the next comparisons: `route-0.1` with the q8 cache, `route-0.2` (longer budget), `route-0.3` (thinking + calculator) and `route-0.4` (fast + calculator).

**`route-0.4`: fast mode + calculator on the worked route** (cold, q8 cache; Claude's reading):

| Run | All | Fast route (48) | Worked route (38) | Calculation (18) | p50 |
|---|---|---|---|---|---|
| `route-0.1` cold, f16 cache | 59% | 76% | 37% | 39% | 8.3 s |
| `route-0.4` cold, q8 cache | 51% | 75% | **21%** | 17% | 7.5 s |

- **q8 cache, first check:** the fast route has identical settings in both runs apart from the cache type. 33 of its 48 answers were reworded, but its score moved only from 76% to 75%. The repeat of `route-0.1` with the q8 cache is still needed to confirm this on the thinking route.
- **The model rarely uses the tool.** Only 4 of 38 worked answers called `calculate` (8 calls, 2 refused), and the calls were trivial (`2**10` four times, `0 + 1`). Answers with arithmetic errors, such as segment offset 753 instead of 745 and fragment sizes without the multiple-of-8 rule, made no call.
- **One gap in the tool:** the model wrote `^` for powers in the NPV question. The calculator refused it, because `^` is XOR, but its error message did not suggest `**`. The model repeated the same expression and ran out of output tokens. A clearer error message is a small fix to make before any re-run.
- **Decision:** not adopted. Fast mode plus the calculator does not replace thinking mode on worked problems.

**`route-0.3`: thinking mode + calculator on the worked route** (cold, q8 cache; Claude's reading):

| Run | All | Worked route (38) | Calculation (18) | Worked p50 | Cut off |
|---|---|---|---|---|---|
| `route-0.1` cold, f16 cache | 59% | 37% | 39% | 79 s | 7 |
| `route-0.3` cold, q8 cache | 55% | **30%** | 36% | 100 s | **12** |

- The fast-route answers were identical, word for word, to `route-0.4`'s: cold runs with the q8 cache repeat exactly too.
- **The tool was hardly used:** 2 calls in 38 worked answers (`2 + 2` and `0`). Thinking mode does the arithmetic in its reasoning instead.
- **More answers were cut off** (12 against 7), and the worked route was slower. Prompt `answer-0.6` and the q8 cache both differ from the baseline, so the cause cannot be separated yet. The `route-0.1` repeat with the q8 cache is needed for that.
- Against the baseline, 4 worked answers got better: TCP/IP Q1A-II and Q5B-II (the multiple-of-8 rule), OS Q2B-I, and TCP/IP Q4A-II. 7 got worse: 4 newly cut off (OOSAD Q3B and Q4A, OS Q5D-II, TCP/IP Q1B), plus TCP/IP Q1A-I (VLSM order), Q4A-I, and Q5B-III (fragment sizes without the multiple-of-8 rule). None of these changes involved a tool call.
**`route-0.1` repeat on the same settings** (2026-12-09 evening; Ollama had updated itself to **0.40.21**, same model digest `500a1f067a9f`; q8 cache; cold):

| Run (all cold) | Ollama, cache | All | Fast route | Worked route | Calculation | Cut off | Worked p50 |
|---|---|---|---|---|---|---|---|
| `route-0.1` | 0.30.11, f16 | 59% | 76% | 37% | 39% | 7 | 79 s |
| `route-0.1` repeat | **0.40.21, q8** | **56%** | 76% | **32%** | 33% | 9 | 82 s |
| `route-0.3` (+ calculator) | 0.30.11, q8 | 55% | 75% | 30% | 36% | 12 | 100 s |
| `route-0.4` (fast + calculator) | 0.30.11, q8 | 51% | 75% | 21% | 17% | 3 | — |

- **The Ollama update changes answers:** only 18 of the 48 fast-route answers match the q8 runs on 0.30.11 word for word. Fast-route scores stay at 75–76% across all four runs.
- **The worked route moves by about ±4 points with any runtime change** (32–37%), so most of `route-0.3`'s drop came from the settings, not from the calculator. The calculator still shows no measurable benefit. Every report records the Ollama version (`model_info.runtime`). From now on, compare only runs with the same runtime and cache settings.
**`route-0.2`: larger output budget on the worked route** (`gen-0.15-think-long`: `num_ctx` 16384, `num_predict` 11000; Ollama 0.40.21, q8, cold; Claude's reading):

| Run | All | Fast route | Worked route | Calculation | Cut off | Worked p50 / max |
|---|---|---|---|---|---|---|
| `route-0.1` repeat | 56% | 76% | 32% | 33% | 9 | 82 s / 180 s |
| **`route-0.2`** | **59%** | 76% | **38%** | **44%** | **5** | 82 s / 294 s |

- **A clean comparison:** both runs used the same runtime, cache and prompts. All 48 fast answers and every worked answer that finished within the old budget are identical. Only 4 previously cut-off answers changed: 2 are now correct (OOSAD Q1C-II break-even 3.05 years; OS Q2A-II CFS virtual runtimes), 1 partial (OS Q5A-I buddy allocation) and 1 wrong (TCP/IP Q1A-II VLSM).
- With 16k context and the q8 cache, the model fits fully on the GPU, so the larger budget costs time only on the longest answers.
- **5 answers are still cut off**, mostly diagram and table walk-throughs (OOSAD Q1C-I and Q3B, OS Q3A, Q4C-II and Q5A-II).
- **Decision (owner, 2026-12-09):** `route-0.2` is the working config. Further experiments compare against it, on Ollama 0.40.21 with the q8 cache, cold. `configs/generation.json` stays the default until the routing rules are checked on the validation split.

- **Decision:** not adopted. With qwen3:8b, offering a calculator through tool calling does not change how the model calculates. Any further work on S2 should first make the model call the tool, for example with a required tool-call step or a clearer error for `^`. Otherwise effort is better spent on the larger output budget (`route-0.2`) and on retrieval (S3).

### 3f. Validation confirmation: `route-0.2` against `gen-0.6` (`eval-all-v0.6`, validation, 82 records; 2026-12-10)

**Decision rule, fixed before the run:** `route-0.2` becomes the default if it scores at least as high as `gen-0.6` overall on validation. Settings are not changed on validation results: the only choices are adopt or don't adopt. Worked-route latency must stay within the owner's tolerance.

**Setup:**
- Ollama 0.40.21, own `ollama serve` with flash attention and the q8 KV cache, cold.
- Validation papers UCCD2003_DECEMBER2025, UCCD2103_MAY2025, UCCN2243_OCTOBER2025, drafted by Claude and verified by the owner. 3 exact repeats of development questions excluded.
- Scores are Claude's reading.

| Config | Score | C / P / W / X / T | OOSAD | OS | TCP/IP | Calculation | Diagram | p50 / max |
|---|---|---|---|---|---|---|---|---|
| `gen-0.6` (default) | 40% | 29 / 8 / 23 / 22 / 0 | 66% | 31% | 31% | 5% | 33% | 7 s / 24 s |
| **`route-0.2`** | **56%** | 36 / 19 / 15 / 7 / 5 | 73% | 46% | 54% | 45% | 50% | 21 s / 286 s |

**Findings:**
- **Fast route (36 records):** answers word for word the same as `gen-0.6` (62%), so the whole gain comes from the worked route. On the worked route, 27 of the 46 answers changed: 18 are better, 0 are worse, and 9 changed code without changing the score.
- **Abstentions:** fewer wrong abstentions (X 22 → 7). The worked route attempts calculations that the fast route refused ("the excerpts do not contain these numbers").
- **Latency:** worked-route p50 73 s (development: 77 s), max 286 s. 5 answers were cut off at the output limit.
- **Retrieval** (`retrieval-0.4`, validation): MRR 0.630, recall@10 0.660, hit@10 0.84 (development: MRR 0.640, recall@10 0.724).
- **Remaining weak spots:** OS state transitions, page replacement, buddy allocation and the CFS weights; TCP/IP NAT interface roles, IPv6 subnet IDs and fragmentation (the multiple-of-8 rule).
- **Router miss:** "give the order of service and the average seek length" goes to the fast route because it contains no worked-route keyword. Seen in the app test, not in this dataset.

**Result:** the rule is met (56% ≥ 40%).

**Decision (owner, 2026-12-10):** adopted.
- `configs/generation.json` is now the routing config `route-1.0`, with the same settings as `route-0.2`. Its fast route is `configs/generation-fast.json` (`gen-0.6`, unchanged).
- The Ollama settings `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` are now permanent Windows user environment variables.

### 3g. Abstention check (S5): `check-0.2` before answering (2026-12-10)

**Problem:** the answer prompt tells the model to refuse when the excerpts lack the concept, but on near-miss questions it often answers from general knowledge, citing unrelated slides. Only one exam record should abstain, so this could not be measured.

**Abstention probes** (dataset-governance.md §7): 50 questions the notes do not answer, verified by the owner. Development 29, validation 15, test 6 (held out).

**Baseline (`route-1.0`, development probes):** 5 of 29 answered anyway.
- 2 were refusals the detector missed: the marker on a later line, or a refusal in plain words.
- 4 were real answers from general knowledge (OS: Peterson's algorithm, readers-writers, Belady's anomaly, shmget).

**Design** (`generation/abstention_check.py`): before answering, one short call with the same model, thinking off. It asks for:
- TOPIC: the course concept or method the question needs;
- QUOTE: one sentence from the excerpts that names it, or NONE.

On NONE the system refuses with a fixed message and the answer model is not called.

**Estimate method:** `scripts/estimate_abstention_check.py`. The check runs before generation and does not change the answer prompt, so only the check calls are needed:
- a refused exam record becomes X (C if it should abstain);
- every other record keeps its stored, scored answer from the cold run.

**Exit rule, fixed in advance** (accuracy-strategy.md S5): missed abstentions down, false abstentions not up.

**Development** (86 exam records, `route-0.2` run, Claude's scores; 29 probes):

| Variant | Exam score | Exam answers refused by the check | Probes refused |
|---|---|---|---|
| None (`route-1.0`) | 59.3% | — | 24 / 29 |
| `check-0.1`, code verifies quote and topic words | 42.4% | 27 (12 were C) | 28 |
| `check-0.1`, refuse only on NONE | 57.0% | 7 (1 C, 2 P) | 28 |
| `check-0.1`, NONE or under half the topic words in the question | 48.8% | 19 | 28 |
| **`check-0.2`, refuse only on NONE** | **59.3%** | **0** | **26** |
| `check-0.2` + refuse if a topic word is in no excerpt | 55.8% | 5 | 28 |

- **Code checks are diagnostics only.** Verifying that the quote is verbatim, and that the quoted excerpt holds every topic word, caught no probe but caused 21 of the 27 wrong refusals. Slide quotes are often stitched from bullets, and topic phrases contain generic words. These checks stay in the report as diagnostics.
- **`check-0.2` vs `check-0.1`:** `check-0.1` named scenario details ("IP data/payload size") as the topic of applied questions and then found nothing. `check-0.2` names the method to apply and never treats the question's own scenario as missing knowledge.
- **The topic-word rule was not adopted.** It catches Peterson and Belady, but also refuses 5 answerable questions on generic words such as "calculation". A looser version would be fitted to one probe.

**Validation** (held out; cold; Ollama 0.40.21 with flash attention and the q8 cache):

| | Probes refused (15) | Exam score (82) | Exam answers refused by the check |
|---|---|---|---|
| `route-1.0` | 10 | 55.5% | — |
| **`route-1.1-check`** | **13** (end to end; the estimate also says 13) | **55.5%** (estimate) | **0** |

- **Still answered (2), both topic drift:** the check named a broader or different topic than the one asked, then found a sentence about it.
  - TCPIP-04, slow start / ssthresh: it named "congestion control".
  - TCPIP-15, the five-state process model asked under TCP/IP: it named "TCP state transitions", and the answer wrongly presents TCP states as the process model.
- **Cost:** about 1.5 s per question (one short call). Refusals skip the answer model, so they are faster than before.
- **Detector fix (`citations.is_insufficient`):** a marker line now counts when nothing above it cites an excerpt. Partial answers with cited content still count as answers. No stored scored answer changes.
- **Second detector fix (after the test run, 2026-12-10):** an unmarked refusal also counts: no citation anywhere, plus "cannot be answered", "insufficient to answer" or "the excerpts do not contain/mention…" in the first paragraph.
  - Over 1,286 stored development and validation answers, it changes only 5 real refusals. No scored exam answer changes.
  - The `route-1.0` baseline above would read 25/29 and 12/15. The `route-1.1-check` figures are unchanged.
  - Details are in the fix log. The test result in §3h is not revised.

**Result:** the exit rule is met on development and validation. Validation missed abstentions fell from 5 to 2 of 15, with no new false abstentions (pilot-sized; indicative only).

**Decision (owner, 2026-12-10):** adopted. `configs/generation.json` is now `route-1.1`: `route-1.0` plus `"abstention_check": {"prompt_version": "check-0.2"}`, the same settings as `configs/experiments/route-1.1-check.json`.

### 3h. Final held-out test run (`route-1.1`, `eval-all-v0.7`, test, 78 records; 2026-12-10)

Protocol: evaluation-framework.md §4b, fixed before any test answer was generated.
- Code: commit `0e3129f`. Corpus: `b34c34a1e4e3`.
- Runtime: qwen3:8b Q4_K_M on Ollama 0.40.21, own server with flash attention and the q8 KV cache.
- Each run was done once, cold, with no technical failures and no reruns.
- Reports:
  - `reports/retrieval/20261210-184032-retrieval-0.4-dense-cpuq`;
  - `reports/generation/20261210-200406-route-1.1`;
  - `reports/abstention/20261210-200505-route-1.1-probes`.

**Answer score (Claude's reading, adopted rules §4a):**

| Split | Records | C | P | W | X | T | Score |
|---|---|---|---|---|---|---|---|
| Development (context) | 86 | | | | | | 59.3% |
| Validation (context) | 82 | | | | | | 55.5% |
| **Test** | **78** | **29** | **28** | **9** | **6** | **6** | **55.1%** |

| Test by | Score |
|---|---|
| OOSAD (24) | 75% |
| Operating Systems (33) | 48% |
| TCP/IP (21) | 43% |
| explanation (18) / comparison (2) / short answer (23) | 78% / 75% / 59% |
| diagram (11) / calculation (24) | 50% / 35% |
| fast route (39) / worked route (39) | 64% / 46% |

**Second reading: the owner's blind sample** (24 answers, stratified; `reports/calibration/test-2026-12-10`). Neither reading is ground truth: the owner's codes are a second reading, not an official marking.
- **Agreement:** exact 83% (20/24), Cohen's kappa 0.78. This meets the 80% target (validation check: 79%, kappa 0.71).
- **Three disagreements are P (owner) vs W (Claude).** Claude is again the stricter reader, in the same direction as on validation:
  - OOSAD Q2B: lists RUP facts instead of its three characteristics;
  - OS Q2A-II: generic CFS description, no time slices;
  - OS Q1A-V: Ready → Blocked instead of Running → Blocked.
- **One is a code definition: TCP/IP Q1C (owner X, Claude C).** It is the `insufficient_evidence` record, and declining it is the expected behaviour. X is defined as "abstained although the notes support an answer", and earlier runs scored a correct decline C. The sheet does not show that the record has no reference answer, which probably explains the X.
- **Effect on the headline:** with the owner's codes on these four items, the test score is 55.8% (Q1C as X) or 57.1% (Q1C as C), against 55.1%. The overall picture does not change.

**Abstention:**
- **Exam records:**
  - The one `insufficient_evidence` record (TCP/IP Q1C, the figure-only link question) was correctly declined.
  - 6 answerable questions were declined (X). The check refused none of them; all came from the answer model.
  - 4 of the 6 are applied questions whose data is in the question itself: Banker's table, semaphore trace ×2, decision table. The model said the figure or table was "not in the excerpts".
  - The other 2 are IPv6 tunnelling and an IPv6 address calculation.
- **Probes:** 5 of 6 refused. The one counted as missed (TCPIP-11, HTTP/2 multiplexing) did decline in prose ("cannot be answered based on the provided excerpts"), but without the INSUFFICIENT EVIDENCE marker, so the detector did not count it. Under the protocol it is reported as missed.

**Retrieval (`retrieval-0.4`):**

| Split | MRR | Recall@10 | Hit@10 |
|---|---|---|---|
| Development (86) | 0.640 | 0.724 | — |
| Validation (82) | 0.630 | 0.660 | — |
| **Test (77 answerable)** | **0.579** | **0.691** | **0.857** |
| Test OOSAD / OS / TCP/IP | 0.634 / 0.603 / 0.473 | 0.711 / 0.866 / 0.379 | 0.917 / 1.0 / 0.55 |

**Latency:**
- Overall p50 11.3 s, max 288 s.
- Fast route p50 5.8 s; worked route p50 54.6 s.
- 6 answers were cut off at the output limit, all on the worked route.

**Reading:**
- The test score (55%) matches validation (55.5%) and is a few points under development (59%). The chosen configuration was not fitted to the earlier splits beyond what a held-out set reveals.
- The same pattern holds as before:
  - explanation and short-answer questions are mostly right;
  - calculations and diagrams are mostly partial;
  - on development, most imperfect answers had a relevant slide in context, so the limit was the 8B model's reasoning. This was not re-analysed on test (context recall 0.66 overall).
- **TCP/IP retrieval is the clearest weak point on test** (recall@10 0.38, hit@10 0.55). That lines up with the lowest subject score.
- **Limits:**
  - Pilot-sized: 78 records, indicative only.
  - The reference answers were drafted by Claude and verified by the owner.
  - The scores are Claude's reading. The owner's blind sample agrees 83%, with the owner slightly more lenient.

**No configuration change follows from this run.** The findings above (the false abstentions on question-supplied data, the unmarked refusal, TCP/IP retrieval) are recorded as candidate work. Testing any fix needs new held-out questions, not this test set.

### 3i. Fix 1, a retry when the model declines covered questions (`route-1.2-retry`; not adopted; 2026-12-10)

**Problem:** on test, every false abstention (X) came from the answer model, and the check refused none of them. The same pattern shows on development and validation: the model declines when the question itself supplies the data, such as values, pseudocode, a scenario or a figure described in text, and the excerpts don't repeat that data. A main-prompt rule had already failed: `answer-0.2` led to 16/16 refusals.

**Change tried:**
- When the pre-answer check found a quote for the topic, but the answer is a refusal (`is_insufficient`), the system asks once more.
- The retry appends note `retry-0.1` to the question. The note gives the check's topic and quote, says data given in the question is the material to work on, and says to decline only if the excerpts don't explain the concept or method.
- A second refusal stands.
- The first answer and its timing are kept in the report (`refusal_retry`).
- Config: `configs/experiments/route-1.2-retry.json`, which is route-1.1 plus `abstention_check.retry_refusal`.

**Decision rule, fixed before the runs** (development and validation only; test not used): adopt only if, over both splits,
1. the exam score does not fall;
2. false abstentions (X) fall;
3. probes refused end to end are at least 38 of 44 (route-1.1: 39, which is 26/29 on development and 13/15 on validation).

**Runs:**
- Cold, same runtime as §3h.
- Reports:
  - `reports/generation/20261210-221120-route-1.2-retry` (development);
  - `reports/generation/20261210-233856-route-1.2-retry` (validation);
  - `reports/abstention/20261210-234357-route-1.2-retry-probes` (development);
  - `reports/abstention/20261210-234554-route-1.2-retry-probes` (validation).
- Every non-retried answer was identical to the earlier route-0.2 run: development 83/83, validation 75/75. So only the retried answers needed new scores (Claude's reading).

| Split | Score before → after | X before → after | Retried | Probes refused, route-1.1 → retry |
|---|---|---|---|---|
| development (86) | 59% → 61% | 3 → 1 | 3 | 26/29 → 23/29 |
| validation (82) | 56% → 57% | 7 → 3 | 7 | 13/15 → 13/15 |

**Retried exam answers:**
- UCCD2103_MAY2024-Q5D-I: X → C.
- UCCD2103_MAY2024-Q1A: X → P. The 7-state diagram is now drawn, but Blocked/Suspend is missing.
- UCCD2003_DECEMBER2025-Q1B-II: X → P. The break-even method is right; the year is wrong.
- UCCD2003_DECEMBER2025-Q5C: X → P. The generalisation is right; the Airline association is missing.
- UCCD2103_MAY2025-Q1A-V and Q1A-VIII: X → W. Generic transition lists, not the scenario's.
- Still declined:
  - UCCD2103_MAY2025-Q1A-VI, Q5B-I and Q5B-III. The pseudocode is in the question, but the model still says it is missing.
  - UCCN2243_MAY2025-Q1C, an insufficient_evidence record, so the decline is correct.

**Probes lost:** the retry turned 3 correct refusals into answers, all near misses:
- ABST-OOSAD-02 (Singleton): answered from general knowledge, citing a slide that only defines design patterns.
- ABST-OOSAD-09 (earned value analysis): answered, then admitted the excerpts don't explain it.
- ABST-OS-04 (copy-on-write on fork): answered, citing a memory-sharing slide that doesn't support it.

In each case the check's quote named a neighbouring topic. The retry note then talked the model out of a correct refusal.

**Decision: not adopted** (the retry was removed from the code on 2026-12-23; the last commit with it is `186e05d`). Rule 3 fails (36 of 44, below 38), while rules 1 and 2 pass. The retry turns 4 X into P/C but also creates 3 confidently cited answers to out-of-syllabus questions. That breaks the evidence policy, which is worse than an honest decline. The default stays route-1.1. The code stays in place, off unless `retry_refusal` is set.

**Possible next step (not started):** retry only when the question carries its own data (a "Figure (as described)" block, code, numeric values or earlier parts). It is cheap to try, but needs the same decision rule. Validation has now been seen twice, so any claim needs care.

### 3j. Development baseline on `eval-all-v0.8` (`route-1.1`, 225 records; 2026-12-13)

(The first comparison against this baseline, `route-1.3-pc` with parent-child retrieval, scored 58% against 56%; see retrieval-design.md §5i, rule step 4.)

The reference for later generation experiments: the dev split grew from 86 to 225 records. The run was cold, on Ollama 0.40.21 with qwen3:8b at digest `500a1f067a9f`, corpus `b34c34a1e4e3`, and `retrieval-0.4`. Report: `reports/generation/20261213-032556-route-1.1`.

Scoring (Claude's reading, §4a rules):
- 81 answers carried their scores over from identical earlier answers;
- 19 cut-off answers were scored T automatically;
- 125 were read.

| Group | n | C | P | W | X | T | Score |
|---|---|---|---|---|---|---|---|
| **All** | **225** | **102** | **48** | **39** | **17** | **19** | **56%** |
| OOSAD | 61 | 44 | 13 | 0 | 1 | 3 | 83% |
| Operating Systems | 101 | 33 | 23 | 24 | 13 | 8 | 44% |
| TCP/IP | 63 | 25 | 12 | 15 | 3 | 8 | 49% |
| fast route | 121 | 75 | 19 | 17 | 10 | 0 | 70% |
| worked route | 104 | 27 | 29 | 22 | 7 | 19 | 40% |

- **By type:** comparison 94%, explanation 76%, short answer 66%, diagram 48%, calculation 33%, other (configurations and commands) 32%.
- **Other measures:**
  - citation validity was 1.0;
  - 89% of answers carried a citation;
  - context recall was 0.709;
  - 15 of 222 answerable questions were declined (X), and all 3 `insufficient_evidence` records were declined correctly.
- **Latency:** p50 10.6 s; the fast route took 5.6 s and the worked route 68 s.

**Retrieval vs answer** (the tables added in §3e):

| Answer slide | n | Score |
|---|---|---|
| in S1–S3 | 161 | 62% |
| in S4+ | 33 | 46% |
| not in context | 28 | 27% |
| cited | 138 | 74% |
| in context but not cited | 56 | 24% |
| (no labels) | 3 | 100% |

- **Retrieval is responsible for a minority of the errors:**
  - Only 28 of 222 labelled answers (13%) lacked the answer slide, and they scored 27%.
  - If those 28 had scored like the in-context answers (about 59%), the overall score would rise by about 4 points.
- **Most lost marks occur with the answer slide already in context:**
  - in context but not cited: 56 answers. This group includes 17 of the 19 cut-off answers and 10 of the 17 wrongful declines.
  - Wrong working on calculations (buddy system, page replacement, VLSM, IPv6 subnets) is the largest group of W answers with the slide in the top 3.
- **Pattern:** ranks S4 and below score lower (46%) than S1–S3 (62%). This fits the known effect that the model leans on the first excerpts, though the groups also differ in question mix.
- **Consequence for the experiments:** retrieval changes (§5i of retrieval-design.md) can recover a few points at most. Calculation handling and cut-off answers on the worked route weigh more.

### 3k. Holdout score of the default (`route-1.3-pc`, `eval-all-v0.9`, holdout, 166 records; 2026-12-16)

The first held-out score of the parent-child default (protocol: retrieval-design.md §5l, step B1).

**Run:**
- 11 older papers, not used before. 61 of the 166 records (37%) are calculations, against 27% on development.
- Cold run on Ollama 0.40.22, qwen3:8b; 3 h 39 min.
- Report: `reports/generation/20261216-011307-route-1.3-pc`.

**Scoring** (Claude's reading, §4a rules):
- nothing carried over, because the papers are new;
- 18 cut-off answers were scored T automatically;
- 148 were read.

| Group | n | C | P | W | X | T | Score |
|---|---|---|---|---|---|---|---|
| **All** | **166** | **62** | **49** | **31** | **6** | **18** | **52.1%** |
| OOSAD | 32 | 15 | 11 | 4 | 0 | 2 | 64% |
| Operating Systems | 82 | 33 | 19 | 19 | 4 | 7 | 52% |
| TCP/IP | 52 | 14 | 19 | 8 | 2 | 9 | 45% |
| fast route | 65 | 31 | 14 | 17 | 2 | 1 | 58% |
| worked route | 101 | 31 | 35 | 14 | 4 | 17 | 48% |

- **By type:**
  - definition 100% (5 records);
  - short answer 68%;
  - comparison 67% (3 records);
  - explanation 54%;
  - diagram 53%;
  - other (configurations and commands) 44%;
  - calculation 43%.
- **Retrieval vs answer:**
  - answer slide in S1–S3: 62% (104 records);
  - in S4+: 40%;
  - not in context: 35% (26 records);
  - cited: 68%.
- **Other measures:**
  - citation validity 0.996: one answer cited an invalid source;
  - 87% of answers carried a citation;
  - context recall 0.645;
  - p50 34 s: fast route 6.6 s, worked route 82 s.

**Abstention:**
- 2 of the 7 `insufficient_evidence` records were declined. The other 5 were answered from loosely related slides and were scored W.
- This is weaker than on test and development, where every `insufficient_evidence` record was declined.
- 6 answerable questions were declined (X). The detector counts 8; the other 2 began with the marker but then answered, and were scored on their content.

**Where marks are lost:**
- **Cut-off answers:** 18 (11%), 17 of them on the worked route and 14 on calculations. Development (`route-1.1`) had 19 of 225 (8%).
- **Calculations:** the same failure kinds as on development:
  - buddy-system splits;
  - two-level page-table sizes taken from a slide example rather than the question;
  - segment offsets;
  - route summarization given as the whole /21 or /20 block;
  - IPv6 /100–/106 prefixes treated as /64.
- **7-state single transitions:** 1 of 3 correct.

**Comparison** (different papers, so this is context, not a test):

| Run | Score |
|---|---|
| `route-1.3-pc`, development | 58% |
| `route-1.3-pc`, validation | 56.1% |
| `route-1.1`, test | 55.1% |
| **`route-1.3-pc`, holdout** | **52.1%** |

The holdout is more calculation-heavy, which is the weakest type. The lower score fits that mix and is not evidence of a regression.

**After the run:**
- No change is made from these results.
- The holdout is used up for the parent-child and glossary decisions.
- A future calculation-handling design must be developed and judged on development data. This score is its held-out reference.

### 3l. Answer-model screen: qwen3.5:9b and deepseek-r1:8b (protocol fixed 2026-12-17, before the runs)

**Why:** calculations are the weakest type: 33% on development and 43% on holdout. Two newer local models that fit the 8 GB card may reason better:
- `qwen3.5:9b`;
- `deepseek-r1:8b`, the DeepSeek-R1-0528 distil on Qwen3-8B.

Larger models do not fit this hardware:
- DeepSeek V4 Flash: the smallest download is 82.5 GB.
- Qwen3.5-35B-A3B: about 21 GB.

The owner approved downloading both models and running this screen (2026-12-17).

**Screen set:**
- `data/evaluation/subsets/dev-v0.9-model-screen-60.jsonl`, development split only (private).
- 40 calculation and 20 other records, drawn with seed 20261217: OS 25, TCP/IP 25, OOSAD 10.

**Baseline:**
- `route-1.3-pc` on development (`reports/generation/20261214-005518-route-1.3-pc`), Ollama 0.40.22, the same runtime as the screen.
- On these 60 records it scores **45.0%**: 18 C, 18 P, 11 W, 3 X, 10 T.
- On the 40 calculations it scores 38.8%: 9 C, 13 P, 9 W, 1 X, 8 T.

**Candidates:**
- `route-1.5-pc-qwen35` and `route-1.6-pc-dsr1`.
- Each is `route-1.3-pc` with only the answer model changed. The same model also runs the abstention check.
- Runs are cold, and answers are scored by Claude's reading under the §4a rules.

**Decision rule:**
- A candidate **passes the screen** if both hold:
  - its score on the 60 records is at least 50.0% (baseline + 5 points);
  - its calculation score is not below the baseline's on the same 40 records.
- A model that passes earns a full development run (225 records), followed by a validation check, before any adoption.
- Adoption and pulling further models stay the owner's decision. qwen3:8b stays the default meanwhile.

**Results (2026-12-17, Claude's reading). Both candidates fail the screen.**

| On the 60 screen records | qwen3:8b (baseline) | qwen3.5:9b | deepseek-r1:8b |
|---|---|---|---|
| Report | `20261214-005518-route-1.3-pc` | `20261217-152458-route-1.5-pc-qwen35` | `20261217-175019-route-1.6-pc-dsr1` |
| Score | **45.0%** | **24.2%** | **20.8%** |
| Calculations (40) | 38.8% | 11.3% | 10.0% |
| C / P / W / X / T | 18 / 18 / 11 / 3 / 10 | 12 / 5 / 2 / 30 / 11 | 10 / 5 / 7 / 17 / 21 |
| Fast route (15) | n/a | 60% | 47% |
| Run time (cold, 60 records) | 1 h 46 min | about 3 h | 2 h 26 min |

**qwen3.5:9b: mostly false abstentions.**
- It declined 30 of 60 answerable questions ("INSUFFICIENT EVIDENCE").
- It applies the prompt's rule to use only the excerpts very literally. It treats numbers and tables given in the question as off-limits, for example:
  - the CFS nice-to-weight appendix;
  - the Ethernet MTU;
  - the base network of a VLSM question.
- When it does answer, it is mostly right (2 W in 60).
- It also runs only partly on the GPU (6.45 GB at a 16k context on 8 GB of VRAM), at about 35 tok/s. It writes long reasoning (median 6,061 output tokens), and 11 answers were cut off.

**deepseek-r1:8b: ignores the thinking-off setting, and its calculations are weaker.**
- The fast route sends `think: false`, but the model still reasons:
  - it spent 500–1,200 output tokens on answers of 50–650 characters;
  - 4 of 15 fast-route answers hit the 1,200-token limit and came back empty.
- 21 answers were cut off in all, including 14 of 25 TCP/IP records. It also had 17 false abstentions.
- When it answers calculations it makes more errors than qwen3:8b:
  - it aborts every process in both deadlock-recovery questions;
  - it uses a 4 KB page in a two-level paging question set with 8 KB pages;
  - it uses the example MTU of 1,000 bytes instead of Ethernet's 1,500.

**Outcome:**
- Neither model earns a full development run. qwen3:8b stays the answer model.
- A prompt written specifically for qwen3.5:9b might reduce its abstentions. That would be a new experiment with its own development rule, not a re-run of this screen.

## 4. Next steps

- **Retrieval:** improve context recall. Candidates:
  - more or larger context;
  - pptx-0.4 picture-placeholder figures with slide titles;
  - adjacent-slide expansion (parent-child).
- **Data (owner decision):** a text description of exam figures for questions that depend on them, e.g. a `QUESTION FIGURE TEXT` section in the authoring template.
- **Human rubric:** score at least the chosen config before claiming quality.
