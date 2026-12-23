# Answer accuracy: diagnosis and strategy

**Status:** plan from 2026-12-07, kept as history. S1 to S5 have been carried out; the results are in the generation and retrieval design notes. The figures below describe the system as it was then. Evidence comes from `generation-design.md` §3–3c and `retrieval-design.md` §5–5c.

## 1. The main issue

Answers to past-year exam questions are not accurate enough. With the most accurate configuration (`gen-0.8-think`), Claude's reading gives about 6 of 16 answerable development questions fully correct and about 3 more almost right. That configuration also takes 35 s per typical answer and never abstains when it should. The default (`gen-0.6`, fast) gets about 3 of 16.

## 2. Diagnosis: where the errors come from

| Cause | Evidence | Questions affected |
|---|---|---|
| **A. Reasoning and arithmetic of an 8B model** | Oracle context (perfect evidence) without thinking does *not* improve answers. Thinking fixes both OOSAD calculations and OS Q1C. Arithmetic slips: NPV 21,141 instead of 11,142. VLSM masks (/28 for 20 hosts). | All 6 calculation questions; OS scenario questions |
| **B. Scenario and state reasoning on chained parts** | OS Q1B-II…V list the whole life cycle or wrong transitions. With perfect evidence and thinking, about 4 of 5 are right. | OS Q1B (5 records) |
| **C. Retrieval vocabulary gaps** | The exam says "7-State process model"; the slide is titled "Two Suspend States" and never names the model (it ranks about 17th). Neither the 0.6B embedder, the 0.6B reranker, nor qwen3:8b expansion bridges this. Two TCP/IP records have no relevant page in the top 20. | OS Q1A, Q1B-III/IV; TCP/IP Q1B, Q1C |
| **D. Abstention** | Thinking mode answers TCP/IP Q1C (cable types, which the notes don't cover) with invented reasons. Only 1 record tests abstention. | 1 record (too few to tune) |
| **E. Output budget and latency** | Thinking truncates long calculations at 6,000 tokens. 12 chunks need `num_ctx` above 8k, which spills to the CPU on the 8 GB GPU. | TCP/IP Q1A-II, Q1B; OOSAD Q1C-I (12 chunks) |
| **F. Measurement** | 17 records, all from Q1 of 3 papers, development split only. Validation and test are empty. Verdicts are Claude's manual reading. A one-answer change moves the score by 6%. | Every decision above |

**Key point:** F limits everything else. 15 past-year papers exist (about 5 questions and 20–33 marked items each), but only 3 Q1s are in the dataset. Most papers are scanned, with no text layer.

## 3. Strategies, in recommended order

### S1. Grow and automate evaluation (fixes F; needed before trusting any gain)

1. **Extend the 3 current papers to all questions (Q2–Q5).** They stay in `development`, because parts of the same paper stay in the same split. Use the established workflow: Claude drafts Step A labels and reference answers from the cited notes; the owner reviews them; nothing is `verified` without the owner. Target: about 45–60 development records.
2. **Fill `validation`** with one other paper per subject (Step A first). It is used to confirm a chosen configuration, never for tuning.
3. **Automatic scoring.** It assists the human rubric and never replaces it (CLAUDE.md §12.7).
   - Numeric check for calculation records: extract final values, compare with the reference values within a tolerance. Deterministic, and it covers about a third of the records.
   - Key-point coverage by an LLM judge with an explicit rubric. Calibrate it against the owner's rubric scores on 20 or more answers, and report agreement.
4. **More should-abstain records:** questions the notes genuinely don't cover, found while labelling new papers. Owner-approved off-syllabus probes are an option.

**Cost:** mainly owner review time. **Effect:** decisions stop resting on 1–2 answers.

### S2. Calculation aid: model writes the method, code does the arithmetic (fixes A for calculations)

- The model emits calculation steps as a small, restricted expression block. A safe evaluator computes the values: `ast` arithmetic only, never `eval`/`exec`.
- The evaluator's results are inserted into the answer, and the steps stay visible to the student.
- For TCP/IP, a deterministic VLSM helper (Python `ipaddress`) can check subnet plans: sizes, masks, next available network, last usable address. Lecture-note rules still decide the method.
- **Measure** with the numeric check: 6 calculation records today, more after S1.
- **Risk:** the model may set up the method wrongly. The evaluator fixes arithmetic, not the setup.
- **Effect:** removes arithmetic slips without thinking mode's latency.

### S3. Contextual chunk enrichment at index time (fixes C)

- This is the "contextual retrieval" approach, run once offline. For each chunk, the model writes 1–2 sentences that situate it in its deck: "This slide shows the process state diagram with two suspend states (the seven-state model)…".
- The sentence is indexed with the chunk. Like query expansion, it is used for search only, never shown as evidence or cited.
- Run it with qwen3:8b plus thinking, since latency doesn't matter offline: 2,187 chunks at about 10–20 s is roughly 6–12 hours, resumable and cached by chunk hash.
- Neighbouring slide titles and the deck title go into the prompt, so naming follows the course.
- **Measure** with retrieval MRR and recall@10 per subject against `retrieval-0.4`, then on generation.
- **Risk:** the model writes a wrong situating sentence. Spot-check a sample and keep the sentences in a reviewable file.

### S4. Route by question type (fixes A, B and E together)

- A lightweight router picks the mode. The type comes from marks, keywords or a fast classification call; the evaluation records also carry `question_type`, but that label must not be used at runtime.
  - **Definitions and short answers:** fast mode, no thinking (about 2–3 s).
  - **Calculations:** S2.
  - **Scenarios and state tracing, comparisons:** thinking mode, with a larger `num_predict` budget.
- For chained parts, state the current part clearly and tell the model to give only the transition for that part. Optionally, pass the system's own previous-part answer. This has a cascade risk, so measure it.
- **Effect:** thinking quality where it matters, without a 35 s average.

### S5. Abstention as its own check (fixes D; only after S1 adds records)

- After answering, a short verification pass asks whether each claim is supported by a cited excerpt. Unsupported core claims lead to abstaining or a partial answer.
- Evaluate it on the larger set of should-abstain records. Report false abstentions and missed abstentions separately.
- **Status (2026-12-10):** built as a pre-answer check (`check-0.2`; generation-design.md §3g) and measured on 50 owner-verified abstention probes. Validation: missed abstentions 5 → 2 of 15, no new false abstentions. **Adopted (owner, 2026-12-10)** in the default `route-1.1`.

### S6. Model and runtime options (fixes A at the root; owner decisions, needs approval)

| Option | Benefit | Cost or risk |
|---|---|---|
| Ollama `OLLAMA_FLASH_ATTENTION=1` + `OLLAMA_KV_CACHE_TYPE=q8_0` | 12k+ context fits on the GPU; thinking stops truncating | Small quality risk from the KV cache; runtime change |
| Larger local model (for example qwen3:14b Q4, about 9 GB) | Better reasoning | Doesn't fit 8 GB of VRAM; partial CPU offload means about 5–10 tok/s |
| Hosted model for comparison only (an upper bound) | Shows the quality ceiling with the same retrieval | Sends lecture notes off the machine (privacy and licensing); paid; outside local-first unless approved |

### Not recommended now

- **Textbooks** (owner question): the notes contain the answers (oracle runs), and adding textbooks risks syllabus drift. See retrieval-design.md §5c and the progress log.
- **More prompt-wording variants:** four prompts were tested with no consistent gain.
- **The 0.6B reranker** (not adopted) and **LLM query expansion** (no gain).

## 4. Proposed sequence

| Step | Work | Who | Exit check |
|---|---|---|---|
| 1 | S1.1 + S1.3: label Q2–Q5 of the 3 papers; numeric checker; judge calibration | Claude drafts, owner reviews | about 45 or more verified dev records; judge agrees with the owner on 80% or more of scores |
| 2 | Re-baseline `gen-0.6` and `gen-0.8-think` on the larger set | Claude | Per-type accuracy table |
| 3 | S2 calculation aid | Claude | Calculation accuracy up vs step 2; no regressions on other types |
| 4 | S3 contextual enrichment | Claude (offline run) | MRR and recall@10 at least as good as dense in every subject |
| 5 | S4 routing | Claude | Overall accuracy at least `gen-0.8-think`'s, with p50 well below 35 s |
| 6 | S5 abstention check | Claude | Missed abstentions down, false abstentions not up |
| 7 | S1.2 validation run of the chosen configuration | Owner labels, Claude runs | Results confirmed on held-out papers |
| — | S6 options | Owner decision | — |

Each step changes one variable, runs on the development split only, and records the configuration and dataset version (CLAUDE.md §17.5).
