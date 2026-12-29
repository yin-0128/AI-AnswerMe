# Calculation improvement design (proposal for owner review, 2026-12-17)

> **Status:** closed. The E1 code was removed on 2026-12-23; the last commit with it is `186e05d`. The E2 prompt stays in `prompts.py`. Approved 2026-12-17. E1 was run on 2026-12-18 and not adopted (see E1 Result). E2 was run on 2026-12-18, scored on 2026-12-23 and narrowly met its rule (see E2 Result), but it failed the validation check on the same day (see E2 validation result). Not adopted (owner decision, 2026-12-23). It follows calculation-aid-design.md (the calculator tool, not adopted) and the answer-model screen (generation-design.md §3l: no better model fits the 8 GB GPU). All development and judging use the development split. The holdout is used up, and the test results are not revised.

## 1. Problem

Calculations are the weakest question type, and qwen3:8b stays the answer model.

| `route-1.3-pc` | Calculation records | C / P / W / X / T | Calculation score |
|---|---|---|---|
| Development (`20261214-005518`) | 59 | 13 / 17 / 15 / 2 / **12** | 36% |
| Holdout (`20261216-011307`) | 61 | (see §3k) | 43% (**14 T**) |

On the worked route as a whole (104 development records, 44%), 16 answers were cut off (T), 23 were wrong (W) and 34 partly right (P).

## 2. What has already been tried

| Tried | Result |
|---|---|
| Calculator tool (fast mode, then thinking mode) | qwen3:8b rarely calls it (4 and 2 of 38 answers). The worked-route score fell. Not adopted. |
| Larger output budget (`num_predict` 11000, `num_ctx` 16384) | Adopted (`route-0.2`). Cut-offs fell from 9 to 5 on the 86-record set, but 12 calculations are still cut off on development. |
| Oracle context (the perfect slides) without thinking | No improvement. Thinking is what helps. |
| Larger or different models | qwen3.5:9b 24%, deepseek-r1:8b 21%, against 45% on the screen. Not adopted. |

Not pursued, for the reasons in calculation-aid-design.md §3:
- model-written programs (a code-execution sandbox, against the security rules);
- per-topic solver functions (they risk fitting the exam papers);
- voting over several thinking runs (it multiplies the 1–5 minute latency).

## 3. Where the marks go (from the development and holdout readings)

1. **Cut-off answers (T): 12 of 59 development calculations (20%), 14 of 61 on the holdout.**
   - The model thinks until it hits the 11,000-token limit, so the student gets nothing.
   - This is the largest single loss.
   - The thinking text is streamed but not kept (`generation/llm.py`). A cut-off answer therefore cannot be finished from its own working today.
2. **Example values used instead of the question's values (W).** The model copies numbers from the slide example instead of using the question's data. Seen on development, holdout and the screen:
   - a two-level page table sized with the slide's 10-bit root and 4 KB pages, when the question gives 8 KB pages;
   - the slide's MTU of 1,000 bytes used for fragmentation instead of Ethernet's 1,500;
   - a 4-bit segment number taken from a slide example.
3. **Wrong procedure (W/P):**
   - buddy-system splits;
   - deadlock recovery that keeps aborting after the deadlock is already resolved;
   - VLSM allocation order;
   - IPv6 prefixes other than /64 treated as /64.
4. **Question data treated as missing (X).** A smaller group with qwen3:8b: 2 development calculations, and 6 holdout records across all types.

## 4. Proposed experiments (one change at a time, development only)

### E1. Rescue for cut-off answers (first: the largest loss, and the cheapest to measure)

**What it does.** When a worked-route answer stops on `done_reason == "length"`, the pipeline makes one more call:
- thinking off;
- the same question and excerpts;
- the end of the captured thinking text (trimmed to fit `num_ctx`);
- the instruction: "write the final answer from this working; say which steps were not finished".

**Code changes (small):**
- `OllamaChat` keeps the thinking text it already receives.
- `answering.py` adds the one rescue call, switched on by a config flag (`rescue_on_length`), and records it in the answer trace.
- The UI and report mark a rescued answer as "finished from cut-off working".
- New prompt id `rescue-0.1`, new config `gen-0.28-think-long-pc-rescue`, route config `route-1.7-pc-rescue`.

**Run:**
- Only the cut-off answers change, because cold runs repeat word for word. So the run covers just the 17 development records that `route-1.3-pc` cut off (12 of them calculations).
- Every other answer carries its score over unchanged.
- About 1.5 h: each record first runs to the 11,000-token limit (about 4 min), then the rescue call.

**Decision rule (fixed before the run):** adopt if all of these hold:
- the rescued answers score at least 40% (C + P/2 over the rescued records), against 0% now;
- any non-rescued answer that the run repeats is identical to before (a determinism check on at least 3 records);
- worked-route p95 latency grows by no more than the rescue call itself (about 30 s).

**Result (2026-12-18; run `20261218-000141-route-1.7-pc-rescue`, Claude's reading): not adopted.**
- **Run:** 20 development records, cold, Ollama 0.40.22, and eval-all-v0.8 with the new `--records` option. The option keeps earlier-part prompts the same as in the full-dataset baseline. The run covered the 17 cut-off records plus 3 non-cut-off controls.
- **Rescue reach:** 16 records were rescued. The 17th cut-off record (UCCN2243_MAY2024-Q5A-III) is on the fast route, which has no rescue, so it stays T. Every rescue call ended normally ("stop"). Each first attempt was word for word the same as the baseline answer. The working was always trimmed to its last 20,000 characters.
- **Score of the rescued answers:** 21.9% (0 C, 7 P, 6 W, 3 X over 16), against 0% before. The rule needs at least 40%, so it **fails**.
  - Calculations (11 rescued): 0 C, 6 P, 3 W, 2 X.
- **Determinism:** the 3 controls were identical to the baseline, so this **passes**.
- **Latency:** worked-route p95 went from 290 s to 298 s. Each rescue call took a median of 16 s (maximum 54 s). This **passes**.
- **What went wrong:**
  - The answer written from the working often discards or contradicts it:
    - C-SCAN in the wrong direction;
    - a segment address split as 4 + 12 bits when the question gives 7 + 9;
    - "Y is 24" in the opening line, then "Y = 3".
  - In 3 cases the rescue declared INSUFFICIENT EVIDENCE: a segment number misread, and two answerable questions (MAY2023 Q1D-II, MAY2024 Q3A-IV).
  - Cut-off records are the hardest questions. The model's working on them is usually already wrong when it runs out of space, so finishing it does not reach the marks.
- **Effect if adopted anyway:** +3.5 points' worth of answers out of 104 worked-route records, about +1.7 points on the worked route, but with 3 new false abstentions. That is below the bar the rule set, so E1 stays off. The code stays in place, switched off by default, for later experiments: `rescue_on_length` is set only in `gen-0.28`.

### E2. Question data first (prompt `answer-0.7` on the worked route only)

**What it does.** Adds two rules to the worked-route prompt:
- values given in the question override example values on the slides;
- the slides supply the method, and their examples are not the data.

It also asks the model to list the given values first, before calculating. This targets losses 2 and 4.

**Run:**
- Development worked route only. The 121 fast-route answers carry over, because the fast prompt is unchanged.
- About 104 records, about 2.5–3 h.
- E2 starts only after E1 is decided, so the two effects stay separate.

**Decision rule (fixed before the run):** adopt if all of these hold:
- the worked-route score rises by at least 3 points over the then-current baseline;
- the calculation score does not fall;
- false abstentions (X) on the worked route do not rise;
- cut-offs (T) do not rise by more than 2.

**Result (run `20261218-033637-route-1.8-pc-qdata`; scored 2026-12-23, Claude's reading): rule met, narrowly. Not adopted yet.**

| Worked route, 104 development records | Baseline `route-1.3-pc` | E2 `route-1.8-pc-qdata` | Rule |
|---|---|---|---|
| Score | 44.2% | **49.0%** (+4.8 points) | at least +3: met |
| Calculation score (53 records) | 39.6% | 43.4% | not lower: met |
| False abstentions (X) | 2 | 2 | not higher: met |
| Cut-offs (T) | 16 | 18 | at most +2: met, at the limit |
| C / P / W | 29 / 34 / 23 | 33 / 36 / 15 | |
| Answer time p50 / p95 | 73 s / 289 s | 74 s / 281 s | |

- **By subject:** Operating Systems 34% → 49%, TCP/IP 47% → 43%, OOSAD unchanged at 64%. The whole gain is in one subject.
- **Per record:** 17 better, 10 worse. With the fast-route scores carried over, the whole development set goes from 57.8% to 60.0%.
- **Uncertainty:** the 95% bootstrap interval of the paired difference is -1.4 to +11.5 points, so no gain at all is still possible.
- **Sensitivity to marking:** marking 4 borderline answers half a mark lower (MAY2023 Q4B; MAY2024 Q2A-II, Q2B-II and Q5A-I, all OS) gives +2.9 points, just below the rule.
- **Scoring method:** 85 answers were read without the baseline marks in view, 18 cut-offs were marked T automatically and 1 was carried over. Marks that had moved were then compared with the baseline answers. Eight were changed to match how the baseline marked an equivalent answer or omission (3 up, 5 down); this lowered the first-pass score from 50.0% to 49.0%.
- **What improved:** slide example values replaced the question's less often. Segment offsets, the CFS weights and one VLSM allocation are now right or nearly right.
- **What got worse:** 10 answers that finished before were cut off, against 8 that now finish. Two calculations were declined because "the data is not in the excerpts".

### E2 validation check (rule fixed 2026-12-23, before the run)

**Run:** `route-1.8-pc-qdata`, cold, once, on the 46 validation records that take the worked route (`eval-all-v0.8`, with `--records`). Fast-route answers do not change. About 1.5 h.

**Baseline:** the same 46 records in `20261214-201526-route-1.3-pc`: 51.1% (16 C, 15 P, 6 W, 2 X, 7 T); calculations 26.3% (19 records).

**Runtime guard:** Ollama has updated itself from 0.40.22 (baseline) to 0.40.25. Before the E2 run, `route-1.3-pc` repeats 6 of these records. If all 6 answers are identical to the baseline, the baseline stands. If any differs, the baseline must be run again on 0.40.25 before the comparison.

**Guard result (2026-12-23, `20261223-112236-route-1.3-pc`): failed.** All 6 answers differ from the baseline, although the questions, prompts, search settings and models are the same. Five of the 6 records were given the same 8 slides, 3 of them in a different order; one had 7 of 8 in common. The recorded runtime version is the only difference found that affects answers. The E2 validation run has not started: it needs a new baseline on the same Ollama version.

**New baseline (owner decision 2026-12-23, before either run):** `route-1.3-pc` and then `route-1.8-pc-qdata` both run cold on the 46 records with Ollama 0.40.25. The conditions below stay the same, but "baseline" now means this new run, not the 2026-12-14 one. Both runs are marked together under the same procedure. The 6 guard records also show whether 0.40.25 repeats its own answers. If the version changes before both runs finish, the comparison is void.

**Confirmed if all of these hold:**
- the score is not below the baseline;
- the calculation score is not below the baseline;
- X is not above the baseline;
- T is not more than 2 above the baseline;
- TCP/IP is not more than 5 points below the baseline (it fell on development).

**Marking:** first without the baseline marks in view; then every moved mark is compared with the baseline answer, and equivalent answers get the same mark.

**Limits:** validation has already informed several decisions and has only 46 such records, so a pass means "no sign of harm on other papers", not a proven gain. Adoption remains the owner's decision.

### E2 validation result (2026-12-23): not confirmed

Runs: `20261223-123315-route-1.3-pc` (new baseline) and `20261223-134915-route-1.8-pc-qdata` (E2), both cold on the same 46 records. Ollama was 0.40.25 at the start and after each run. All 6 guard records repeated word for word in the new baseline. Scores are Claude's reading.

| 46 worked records | New baseline | E2 |
|---|---|---|
| C / P / W / X / T | 21 / 12 / 10 / 0 / 3 | 17 / 19 / 3 / 2 / 5 |
| Score | 58.7% | 57.6% |
| Calculations (19) | 55.3% | 47.4% |
| OOSAD (9) | 66.7% | 72.2% |
| Operating Systems (16) | 50.0% | 56.2% |
| TCP/IP (21) | 61.9% | 52.4% |

| Condition | Result | Met? |
|---|---|---|
| Score not below the baseline | 57.6% vs 58.7% | no |
| Calculations not below the baseline | 47.4% vs 55.3% | no |
| X not above the baseline | 2 vs 0 | no |
| T at most 2 above the baseline | 5 vs 3 | yes |
| TCP/IP at most 5 points below the baseline | 9.5 points below | no |

- **Changes:** 5 answers scored higher and 5 lower. The gains were mostly W to P; the losses were mostly full answers that became partial or were cut off.
- **TCP/IP fell on both splits** (development 47% to 43%). Here E2 gave subnets out of size order (Q1A-II, Q1B) and did not round fragment data to a multiple of 8 (Q5B-III), where the baseline was right.
- **Borderline marks do not change the outcome.** Raising E2's two most debatable marks (OS Q2A-I, TCP/IP Q4A-II) to C gives 59.8% overall, but calculations (50.0%), X and TCP/IP (7.1 points below) still fail.
- **Decision (owner, 2026-12-23):** E2 is not adopted. `route-1.3-pc` stays the default. The prompt and configs stay in the repository as a record.

**Effect of the Ollama update.** The unchanged default scored 51.1% on these records on 0.40.22 and 58.7% on 0.40.25 (9 answers higher, 5 lower). This does not show that the new version is better: it is one run of each on 46 records, and the two runs were marked on different days. It does show that a runtime update alone can move this score by more than the whole E2 gain on development (4.8 points). Later comparisons therefore need both sides on the same Ollama version.

### Confirmation

- Each adopted change gets one validation run on the affected records, with the rule fixed beforehand and run once only.
- Adoption remains the owner's decision.

## 5. Later candidates (not in this plan)

- **Worked-example retrieval:** add the lecture's worked-example slide for the detected topic to the context. This is a retrieval change with a risk of fitting the topics.
- **Lower thinking budget plus rescue:** if E1 works, a lower `num_predict` might cut latency while keeping the score.

## 6. Risks

- **Rescued answers can be confidently wrong.** Mitigations: the "finished from cut-off working" label, and scoring by the normal rules (a wrong rescue scores W, no better than T).
- **Trimmed thinking can drop the key step.** The rescue keeps the end of the working, where the latest computed values usually are. Measured by E1.
- **Fitting the development papers.** Both rules are general (they don't depend on the topic), and each is confirmed once on validation.
- **Scores are Claude's reading.** Owner scores remain a second reading.

## 7. Decisions needed

1. Approve E1 (code, prompt `rescue-0.1`, about a 1.5 h run on the 17 cut-off development records) and its rule.
2. Approve E2 to follow E1 (prompt `answer-0.7`, about a 2.5–3 h development run) and its rule.
