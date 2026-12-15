# Answer judge design (roadmap item 4)

**Status:** Design approved by the owner (2026-12-13), with the recommended options in §9. Built; correctness checked once on 2026-12-15 (§8): `judge-correct-0.2` misses the §6 rule on the human check, so the judge stays a **diagnostic only**.

## 1. Purpose and limits

The judge is an automated, local reader that scores generated answers. It applies the rubric that Claude and the owner already use, plus a faithfulness check that nobody runs today. It is a **triage aid**, under the rules of CLAUDE.md §12.7 and evaluation-framework.md §4:

- **It never replaces a reported score.** The headline scores stay Claude's reading, with the owner's blind codes as the second reading.
- **It is calibrated before use,** against at least 20 human-rated answers. The model, prompt and rubric versions are recorded with every judged run.
- **Disagreements are inspected,** not averaged away.
- **It runs locally:** qwen3:8b on Ollama. A hosted judge would send course content off the machine, which needs a separate privacy decision (S6).

**What it is for:**
1. **Screening experiments.** A config can be judged in about half an hour before anyone spends hours reading 225 answers. Only configs that look promising get a full reading.
2. **Ordering the reading.** Answers the judge marks W, or unfaithful, are read first.
3. **Faithfulness.** It measures the share of answer claims the supplied slides support. This is CLAUDE.md §12.4's "unsupported claim rate", which today is not measured at all.

## 2. Measures

| Measure | Question it answers | Basis | Status |
|---|---|---|---|
| **Answer correctness** | Does the answer contain the key points? | Reference answer and reviewer key points | v1 |
| **Faithfulness** | Is each claim in the answer supported by the slides the model was shown? | The supplied excerpts (S1..Sn) | v1 |
| **Citation support** | Does the cited slide support the sentence that cites it? | The cited excerpts | v1, a by-product of faithfulness |
| Context precision / recall (RAGAS) | Did retrieval bring the right slides? | Labels | **Not judged.** The labelled retrieval metrics (recall@K, MRR) and the retrieval-vs-answer tables already answer this from human labels, which is better than an LLM's guess. |

**Not judged:**
- X (declined) and T (cut off): code already detects them, and they keep their automatic codes.
- `insufficient_evidence` records: a decline is correct by definition.
- Diagrams beyond their text description.

### 2a. Answer correctness: key point by key point

An 8B model is more reliable at narrow, checkable judgements than at an overall grade.

1. For **each key point**, the judge returns `present`, `partial` or `absent`, plus the short answer span it relied on. It is given the question, the marks, the reference answer and the key points.
2. A **fixed rule in code**, not the model, turns the verdicts into the existing code. It mirrors the adopted rules (evaluation-framework.md §4a):
   - **C:** every key point `present`, or `partial` only on a minor point (key-point weight at most 1 of 4 or more marks);
   - **P:** at least one key point `present` or `partial`, short of C. Rule 1, the right method with a wrong result, counts as `partial`;
   - **W:** no key point `present` or `partial`;
   - **contradiction:** an answer that states the opposite of a key point ("Yes" where the reference says "No") gets `absent` on that point, with the span recorded.
3. This yields the same C/P/W scale, so agreement and kappa compare directly with the owner's and Claude's codes (`evaluation/calibration.py`).

**Records without key points:**
- Some diagram records have no key points. The judge then compares the answer with the reference answer as one point.
- A record with neither key points nor a reference answer is skipped.

### 2b. Faithfulness and citation support

1. **Claim split:** the answer is split into short factual claims, keeping the `[S…]` labels each claim carries. A separate call is used, or sentence splitting by code if that proves good enough (decided on development data, §5).
2. **Support check:** each claim is checked against the excerpt or excerpts it cites. A claim without a citation is checked against all supplied excerpts. The verdict is `supported`, `not supported` or `contradicted`.
3. **Reported per answer:**
   - **faithfulness** = supported claims / all claims;
   - **citation support** = cited claims whose cited excerpt supports them / cited claims;
   - **unsupported claims**, listed with their text.
4. **Given facts:** facts given in the question count as supported. The answer prompt already treats them as given, and the judge is shown the question.

Worked calculations need care: an arithmetic step is not a claim about the slides. A step counts as supported when the method it uses is in an excerpt or the question. A wrong number is a correctness matter, not a faithfulness one.

## 3. Judge model and runtime

- **Model:** qwen3:8b (the answer model's digest), thinking **off**, temperature 0, seed 1, `num_ctx` 16384.
  - **Structured output:** Ollama's `format` with a JSON schema per prompt; invalid JSON counts as a judge failure and is reported.
  - **Small code change:** `OllamaChat` gets an optional `format` parameter.
- **Self-preference risk:** the judge is the same model that wrote the answers.
  - Models tend to rate their own outputs higher.
  - Judging against reviewer key points, rather than "is this a good answer", limits this. The calibration in §5 measures whether the judge is more lenient than the human readers.
  - A different judge model is the remedy if it is. The installed `llama3` (8B) belongs to the owner and is not used without approval (§9).
- **Thinking on** would likely judge better, but at minutes per answer. It would be tried only if thinking off misses the target, as a separate measured variant.
- **Cost estimate, to be measured:**
  - Correctness: one call per answer, about 5–10 s, so about 20–40 min for 225 answers.
  - Faithfulness: one or two calls per answer, about 1–2 h.
  - Neither can run alongside a generation run, because both need the GPU.

## 4. Inputs, outputs and versions

- **Input:** a generation report (`reports/generation/<run>.json`) and the dataset it names, for the question, marks, reference answer, key points and labels.
- **Output:** `reports/generation/<run>.judge.json`, private like all reports. It holds:
  - `judge_version`, the prompt versions (`judge-correct-0.1`, `judge-faith-0.1`), the model digest and the Ollama version;
  - per record: key-point verdicts with spans, the derived code, claims with verdicts, faithfulness, citation support and judge failures.
- **Code:**
  - `evaluation/judge.py`: prompts, the derivation rule and the claim split;
  - `scripts/judge_generation_run.py`: runs the judge and prints the same tables as `score_generation_run.py`, labelled "judge, not a reading";
  - comparisons reuse `evaluation/calibration.py`.

## 5. Calibration plan: split by question, never tuned on held-out answers

| Step | Data | Answers (approx.) | Use |
|---|---|---|---|
| **Tune** | Claude-scored development runs of 2026-12-08..10 on the **86 original dev records** | about 60 distinct answers, stratified by Claude's code | Prompt and rule iteration. Every change is versioned. |
| **Check** | The 2026-12-13 `route-1.1` baseline on the **139 newer dev records** (questions the judge was never tuned on) | 111 answered (C 61, P 28, W 22; the 28 T and X are excluded), Claude's codes | Run **once** with the frozen judge. Agreement with Claude. |
| **Human check** | The owner's blind codes: `val-2026-12-10` (24) and `test-2026-12-10` (24) | 48 | Run **once**, after the Check step. Agreement with the owner, the human reference. No changes afterwards. |
| Faithfulness check | 20 answers from the Check set, claims read by Claude, plus an owner spot-check of 10 if the owner wants | about 100 claims | Claim-level agreement |

- **Integrity:**
  - The human-check answers include test-split answers. They only measure the judge; they never tune it.
  - The RAG system is not changed on the basis of anything in this study.
  - The test split's results (§3h of generation-design.md) are not revised.
- **What is reported:**
  - exact agreement and kappa;
  - the confusion table;
  - **direction**: lenient vs strict against the reference, which matters for self-preference;
  - agreement by subject and by route.

## 6. Decision rule (proposed; fixed before the Check run)

The judge may be used for triage (§1) only if, on the **human check (48)**:
1. exact agreement with the owner is **at least 70%** and Cohen's kappa is **at least 0.6**; for comparison, Claude reached 79–83% and 0.71–0.78; and
2. it is **not more lenient** than the owner: judge-higher disagreements do not outnumber judge-lower ones by more than 2.

On the **Check set**, agreement with Claude of **at least 70%** is required as a second reading, because Claude is the stricter reader.

**Faithfulness** is used if claim-level agreement with Claude's reading is **at least 80%**.

If the rule is missed:
- the judge stays a diagnostic only;
- the disagreements decide the next variant: thinking on, a different judge model with approval, or a narrower rubric.

## 7. Risks

| Risk | Mitigation |
|---|---|
| Self-preference: lenient on its own answers | Key-point judging; a leniency check in the rule; another judge model as a fallback (approval needed) |
| Over-strict on paraphrase, which the semantic-equivalence rule (§12.4) forbids | The prompt states that any academically equivalent wording counts; disagreements are inspected |
| Calculation answers: right method, wrong numbers | The `partial` verdict and the derivation rule. `judge-correct-0.1` does **not** show the numeric hint (`numeric_check.py`), because its numbers include the key-point weights; it is added in a later version only if calculation agreement is low on the tuning pool |
| Prompt injection from slide or answer text | Excerpts and answers are passed as quoted data with the same rule as the answer prompt; the JSON schema limits the output |
| Tuning on the evaluation | The split above; versions frozen before the Check and Human-check runs |
| Cost | Correctness first; faithfulness on demand |

## 8. Implementation steps (after approval)

1. `OllamaChat(format=...)`, test-first.
2. `judge.py` correctness prompt, derivation rule and tests with fake models. Tune on the 86-record pool. Freeze `judge-correct-0.1`.
3. Faithfulness: the claim split and the support prompt. Tune on the same pool. Freeze `judge-faith-0.1`.
4. Check run, then Human-check run. Report against §6 in this doc and the progress log.
5. If adopted: use it for screening (§1). Every reported score stays a reading.

**Progress:**
- **Step 1 and the correctness part of step 2 are built (2026-12-13):**
  - `OllamaChat(format=...)`;
  - `evaluation/judge.py`: prompt `judge-correct-0.1`, JSON schema, parsing by point number, the derivation rule, skips, `judge_rows` (resumable) and `compare_with_reader`, which reports agreement, kappa, judge higher or lower, and disagreements;
  - `scripts/judge_generation_run.py`, which writes `<run>.judge.json`.
- **Faithfulness part built (2026-12-13):**
  - Prompt `judge-faith-0.1`.
  - **Claim split by code** (`split_claims`):
    - sentences and list items, each with its `[S…]` labels;
    - lead-in lines ending in ":" and fragments under 3 words are dropped, and labels after a full stop join the previous claim;
    - at most 30 claims.
    - On the 86-record dev run this gives a median of 5 claims; 3 answers hit the cap, and 5 have none (mostly declines). Whether a model-based split is needed is decided on the tuning pool.
  - **Excerpts:** rebuilt from `data/processed` with the run's chunking. Old reports are matched by evidence location: all 1,800 evidence items of the dev baseline resolve, and 16 split slides give all their parts (recorded as `joined`). Reports from now on also store each excerpt's `chunk_id`, for an exact match.
  - **Scores:** faithfulness and citation support are computed in code.
  - **Script:** `scripts/judge_generation_run.py --part faithfulness`.
- **Tuning pool `judge-pool-v1` built (2026-12-13)** with `scripts/make_judge_pool.py` (seed 13). It is private, in `reports/generation/judge-pool-v1{,.scores}.json`.
  - Sources: the 10 Claude-scored development runs on the 86 original records (2026-12-08..10).
  - Contents: 60 answers, 20 each of C, P and W, at most one answer per record. X, T, decline records and answers with conflicting codes are left out.
  - By subject: OS 25, TCP/IP 21, OOSAD 14. By type: calculation 16, explanation 13, diagram 11, comparison 7, short answer 7, other 6.
  - Checked: none of its records are among the 139 Check-set records.
  - The pool file is report-shaped, so `judge_generation_run.py` judges it directly.
- **First tuning run (2026-12-15), `judge-correct-0.1` on `judge-pool-v1`:** `reports/generation/judge-pool-v1.judge.json` (private), about 5 minutes.
  - Against Claude's codes: 57 judged, **exact agreement 51%, kappa 0.26**. Judge higher 22, lower 6. 3 judge failures (wrong or missing point numbers in the JSON).
  - **Main pattern: too lenient.** 17 of the 22 higher are W → P: the judge marks a key point `partial` for an answer that only names the topic or uses a wrong method. 5 are P → C.
  - Far below the §6 thresholds (70%, kappa 0.6, not more lenient). Next: a stricter `partial` definition in `judge-correct-0.2` (partial only with the right method or part of the content stated), and a retry or clearer numbering for the failures. Tuned on this pool only.
- **Tuning iterations (2026-12-15), all on `judge-pool-v1` only.** Results are kept as `reports/generation/judge-pool-v1.judge-correct-0.{1,2}.json`, and the 0.3 run in `judge-pool-v1.judge.json`.

| Prompt | Change | Exact | Kappa | Judge higher / lower | Failed |
|---|---|---|---|---|---|
| `judge-correct-0.1` | as designed | 51% | 0.26 | 22 / 6 | 3 |
| `judge-correct-0.2` | strict `partial`: only correct content counts; a wrong value or wrong method is `absent`; exact point numbering | **64%** | **0.46** | 15 / 6 | 2 |
| `judge-correct-0.3` | 0.2 plus evidence copied word for word from the answer, checked in code (unquoted credit becomes `absent`); retry with feedback | 58% | 0.38 | 11 / 14 | 0 |
| `judge-correct-0.4` | the 0.2 text with **thinking on** (`--think`, `num_predict` 8000); owner approved 2026-12-15 | 65% | 0.48 | 14 / 7 | 0 |

  - **Retry:** from this tuning on, an unusable reply is retried once with a message saying what was wrong, and the retry is recorded. At temperature 0 an identical request gives the identical reply, so a plain retry did not help (0.2 still failed twice); the feedback retry left no failures in 0.3.
  - **Why 0.3 is worse:** the judge often copies its "evidence" from the key point or the reference answer, not from the answer, even when told to quote the answer. The quote check then removes credit from correct answers (37 points, many on answers Claude coded C). The check measures the judge's copying habit, not the answer.
  - **Remaining 0.2 disagreements:** mostly calculation and configuration answers, where the judge credits a point the answer states with a wrong value (for example 155.1.152.62 for 155.1.154.62) or credits the method when the method is misapplied.
  - **Thinking on (0.4):** 27 minutes for the 60 answers against about 5 for 0.2, for one more point of agreement. The W/P boundary is unchanged (11 answers Claude coded W are judged P). By type, agreement is diagram 9/11, comparison 5/7, explanation 9/13, calculation 10/16, other 3/6, short answer 3/7. No type is clearly reliable, so a narrower scope does not rescue it.
  - **Status:** best is `judge-correct-0.2` at 64% and kappa 0.46, below the §6 bar (70%, 0.6). Following the bounded-correction rule (CLAUDE.md §17.3), tuning stopped after two correction attempts, for the owner to choose the next variant (§6: thinking on, another judge model with approval, or a narrower rubric). The Check and Human-check sets have not been used.

## 9. Decisions for the owner

**Owner decision (kow, 2026-12-13): the recommended option on all four.**
- The 48 owner-coded answers are used once, as the human check.
- The thresholds in §6 are adopted: 70%, kappa 0.6, not more lenient than the owner.
- The judge model is qwen3:8b only; `llama3` is not used.
- v1 covers correctness and faithfulness.

The options as put to the owner:

1. **Use of the 48 owner-coded answers (24 of them test answers) as the one-time human check.** Recommended: yes. It measures the judge only and changes nothing in the RAG system.
2. **The thresholds in §6:** 70% / kappa 0.6 / not more lenient. Higher, for example 80%, is safer but may be out of reach for an 8B judge.
3. **Judge model:** qwen3:8b first (recommended). Using the installed `llama3` as a second judge needs approval.
4. **Scope of v1:** correctness and faithfulness (recommended), or correctness only first (faster to build and run).

## 10. One-time checks of the frozen judge (2026-12-15)

**Owner decision (2026-12-15):** freeze `judge-correct-0.2` (thinking off, the best on the tuning pool) and run the one-time checks of §5. Nothing is tuned afterwards.

| Check | Answers | Exact | Kappa | Judge higher / lower | Rule (§6) |
|---|---|---|---|---|---|
| **Check set** vs Claude: `route-1.1` development baseline, the 139 newer records | 109 judged (the 28 X and T scored by code; 2 others skipped) | **84%** | **0.74** | 9 / 8 | ≥ 70%: **met** |
| **Human check** vs the owner: `val-2026-12-10` and `test-2026-12-10` | 39 judged (9 X scored by code, all X for the owner too) | **59%** | **0.37** | 7 / 9 | ≥ 70% and kappa ≥ 0.6: **not met**; not more lenient: met |
| — validation sample | 20 | 75% | 0.60 | 2 / 3 | |
| — test sample | 19 | 42% | 0.14 | 5 / 6 | |
| Same 39 answers vs Claude (for comparison) | 39 | 69% | 0.53 | 9 / 3 | |

- Counting the 9 declined answers as agreements (code and owner both give X), agreement with the owner would be 32 of 48 = 67%. That is still below 70%.
- **Decision under §6:** the rule is missed, so the judge stays a diagnostic. It is not used to screen experiments or order the reading. Faithfulness (§2b) is not run, since correctness already fails.
- **Reading:**
  - On the check set, at the natural mix of codes (mostly C), the judge agrees with Claude 84% of the time. That is close to Claude's own agreement with the owner (79–83%). The tuning pool (64%) was harder by design: 20 W, 20 P, 20 C, at most one answer per record.
  - Against the owner it is poor, especially on the test sample (42%). Most disagreements are on the P/W line in both directions: the owner gives P where the judge gives W (8 answers), and the judge gives P or C where the owner gives W or P (6).
  - The judge is neither more lenient nor stricter overall. It disagrees on which partial answers deserve credit.
  - Small samples (20 and 19 answers) mean these figures are uncertain, in both directions.
- **Not done, by the integrity rule of §5:** no change to the judge after these checks, and no second human-check run. Any new variant (§6: a narrower rubric; a different model needs the owner's approval) would need a new human-coded sample, for example from new papers.
- **Reports** (private): `reports/generation/20261213-032556-route-1.1.judge.json` and the `.judge.json` files of the three calibration runs.

