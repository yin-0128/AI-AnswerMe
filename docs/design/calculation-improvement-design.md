# Calculation improvement design (proposal for owner review, 2026-12-17)

> **Status:** proposal. Nothing is built or run yet. It follows calculation-aid-design.md (the calculator tool, not adopted) and the answer-model screen (generation-design.md §3l: no better model fits the 8 GB GPU). All development and judging use the development split. The holdout is used up, and the test results are not revised.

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
