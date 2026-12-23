# Search improvement plan (proposal for owner review, 2026-12-23)

> **Status:** plan, rules and the model download approved 2026-12-23 (steps 1 and 2). **S1 was tested the same day and failed its search rule** (see S1 result), so it stops. The perfect-search test (§4a) gained 10.7 points on the 98 records where search misses a slide, which left the choice to the owner. **Owner decision 2026-12-23: stop work on search.** S2 was not run. It follows the two calculation experiments that were not adopted (calculation-improvement-design.md). All choices are made on the development split; validation is used once, to confirm; the holdout is used up.

## 1. Problem

The answer model sees 8 slides. On development (223 labelled records, `retrieval-0.12-parent-child`, answers of `20261214-005518-route-1.3-pc`, Claude's marks):

| Labelled slides among the 8 | Records | Score | Marks lost |
|---|---|---|---|
| all | 124 | 67% | 40.5 |
| some | 74 | 47% | 39.5 |
| none | 25 | 40% | 15.0 |

So 57% of the lost marks are on the 99 records where some labelled slide is missing.

**Upper limit.** If all 99 scored like the first group (67%), the development score would rise by about 10 points. The real gain will be much smaller: no search finds everything, and these may simply be harder questions. The 124 records with every slide still lose a third of their marks, and search cannot fix those.

**Where the missing slides are.** Share of the labelled slides found, by search depth:

| Top | All | OOSAD | OS | TCP/IP | Records with every slide |
|---|---|---|---|---|---|
| 8 (now) | 0.731 | 0.795 | 0.774 | 0.596 | 56% |
| 12 | 0.791 | 0.871 | 0.812 | 0.676 | 65% |
| 20 | 0.873 | 0.928 | 0.907 | 0.764 | 74% |

Many missing slides are found but ranked just too low. That leaves two things to try: rank better (S1) or show more slides (S2).

## 2. Already tried, not repeated

| Tried | Result |
|---|---|
| BM25 and hybrid search (retrieval-design.md §5j) | not adopted |
| Small reranker, 0.6B (§5c) | not adopted |
| LLM query rewriting (§5f, §5g) | not adopted; line stopped |
| LLM descriptions added to slides (§5d) | not adopted |
| Course glossary (§5k, §5l) | not adopted |
| Parent-child search (§5i) | adopted; the current default |
| 12 slides (generation-design.md §3c) | tried on 17 questions only |

The search model itself, `qwen3-embedding:0.6b`, has never been changed.

## 3. S1: larger search model

**Change:** `qwen3-embedding:4b` instead of `:0.6b`. Nothing else changes: same slides, child chunks, query text, instruction and 8 slides.

- **Why this model:** same family, same query format, runs in Ollama, Apache 2.0 licence. Listings give about 2.5 GB for the 4-bit build. The exact tag, size and digest are checked on the official page before the download and recorded after it.
- **Why not 8B:** about 4.7 GB, and slower still on the CPU. It is not part of this plan.
- **Hardware:** the answer model fills the 8 GB GPU, so queries must run on the CPU, as they do now. Slides are embedded once on the GPU with the answer model unloaded.
- **Main risk:** slow queries. The 0.6B model takes about 0.5 s per query on the CPU. The 4B model has almost seven times as many parameters, so 3 s or more is plausible. This is measured first.

**Code:** a new config, `retrieval-0.19-pc-emb4b`, with 8 added to the measured depths. Vectors are cached per model, so the current index is not touched.

**Search rule** (development, 223 records, against `retrieval-0.12` rerun on the same Ollama version). All must hold:
1. recall@8 rises by at least 0.03;
2. MRR falls by no more than 0.01;
3. no subject's recall@8 falls by more than 0.03;
4. more records gain recall@8 than lose it;
5. query time on the CPU, with the answer model loaded, is at most 3 s at the median, and the answer model stays fully on the GPU.

If any condition fails, S1 stops there and no answers are generated.

### S1 result (2026-12-23): search rule not met, stopped

`qwen3-embedding:4b` (Q4_K_M, 2.5 GB, digest `df5bd2e3c74c`), Ollama 0.40.25, development, 223 records, `eval-all-v0.9`. Reports: `reports/retrieval/20261223-140613-retrieval-0.12-parent-child` (control, with 8 added to the depths) and `20261223-142402-retrieval-0.19-pc-emb4b`.

| | 0.6B (control) | 4B | Change |
|---|---|---|---|
| recall@8 | 0.733 | 0.670 | -0.062 |
| recall@8, OOSAD | 0.795 | 0.760 | -0.035 |
| recall@8, OS | 0.774 | 0.688 | -0.085 |
| recall@8, TCP/IP | 0.603 | 0.551 | -0.052 |
| recall@20 | 0.875 | 0.857 | -0.018 |
| MRR | 0.649 | 0.542 | -0.107 |
| Records with every labelled slide in the top 8 | 125 | 113 | -12 |

- **Rule:** conditions 1 to 4 all fail. recall@8 rose on 21 records and fell on 61. The 95% interval of the recall@8 change is -0.100 to -0.025.
- **Speed (condition 5):** met. With the answer model loaded and fully on the GPU, a query took 1.9 s at the median and 3.5 s at most (0.6B: 0.6 s and 1.1 s; 15 questions, CPU).
- **No technical fault found** (15 questions): CPU and GPU vectors agree (cosine at least 0.996), batches equal single calls, and adding an end-of-text token changes little (at least 0.992). All 3,072 slide vectors are finite and distinct.
- **Label check:** for 20 of the 61 records that fell, the opening text of the new unlabelled slides was read. In about 12, at least one looked useful (for example a second Buddy System example, or a port-forwarding answer slide). In the rest they were title slides, a different topic, or absent. The labels therefore probably understate the 4B model, and the true gap may be smaller. The check gives no sign that the 4B model is better. Labels were not changed.
- **Vocabulary gap:** the "7-state" slide moves from about rank 19 to rank 14 on most of its questions, still outside the 8 slides shown.
- **Outcome:** S1 stops here, as the rule says. No answers were generated. `retrieval-0.12-parent-child` stays the default.

## 4. S2: 12 slides instead of 8

**Change:** `max_chunks` 12 on both routes. The 2,400-word limit stays, so the prompt still fits next to the thinking budget. It uses the S1 search model if S1 passes its search rule, and the current one if not.

- **For:** no download, and with the current search the share of records with every slide rises from 56% to 65%.
- **Against:** more irrelevant slides may distract the model or lengthen its thinking, so cut-offs may rise. The gain also looks small: the 21 records that become complete at 12 lose only 10 marks in total today.

## 4a. Perfect-search test (owner decision 2026-12-23, reading fixed before the run)

**Question:** how many marks could better search recover at most? S2 is on hold until this is known.

**Records:** the 98 development records where the current search misses at least one labelled required slide in its top 8 (control run `20261223-140613`): OS 42, TCP/IP 33, OOSAD 23.

**Runs:** the default `route-1.3-pc`, cold, on one Ollama version, twice: with today's search, and with `--oracle-context`, which puts all labelled slides first and fills the remaining places with search results. The 8-slide and 2,400-word limits stay. Seven records need more than 8 slides, so even this run cannot show them everything. About 2 h per run.

**Reading** (perfect search minus today's search, Claude's marks, both sets marked under the same procedure):

| Gain on the 98 records | Meaning |
|---|---|
| 15 points or more (about 6.6 points on all of development) | search is worth more work |
| 5 points or less (about 2.2) | stop working on search; the answer model is the limit |
| in between | the owner decides, with the 95% interval |

This is a diagnostic, not a candidate: the labels exist only for exam records, so the app can never search like this. The labels are also incomplete (S1 result), so the true ceiling may be a little higher.

### Perfect-search result (2026-12-23)

Both runs used Ollama 0.40.25 and the same 98 records. Marks are Claude's reading.

| Group | n | Today's search | Perfect search | Gain |
|---|---|---|---|---|
| **All** | 98 | 47.4% | 58.2% | **+10.7** |
| OOSAD | 23 | 69.6% | 73.9% | +4.3 |
| Operating Systems | 42 | 36.9% | 46.4% | +9.5 |
| TCP/IP | 33 | 45.5% | 62.1% | +16.7 |
| Calculations | 30 | 40.0% | 51.7% | +11.7 |

- **Codes:** today C 31, P 31, W 15, X 15, T 6; perfect search C 43, P 28, W 12, X 6, T 9. 26 records improved and 9 got worse.
- **95% interval:** +3.6 to +17.9 points (resampling records).
- **Borderline marks:** lowering six debatable perfect-search marks gives +7.7; raising three gives +12.2. The reading does not change.
- **Reading:** between 5 and 15 points, so the owner decides. **Decision (owner, 2026-12-23): stop work on search;** S2 is not run.
- **In context:** +10.7 on these 98 records is at most +4.7 on all 225 development records. The app cannot search perfectly, so a real change would recover only part of that.
- **What search does not fix:** with the right slides supplied, 42% of the marks on these records are still lost, and cut-offs rise from 6 to 9. The answer model is the larger limit.

## 5. Answer test

Search scores alone do not decide adoption. Runs are cold, on all 225 development records, on one Ollama version:

| Run | Search model | Slides | When |
|---|---|---|---|
| A | current | 8 | always (new baseline on the current Ollama version) |
| B | 4B | 8 | only if S1 passes its search rule |
| C | 4B if S1 passes, otherwise current | 12 | always |

**Comparisons:** B against A (search model). C against B if B exists, otherwise against A (slide count).

**Answer rule for each change.** All must hold:
1. the score rises by at least 2 points;
2. no subject falls by more than 3 points;
3. X rises by no more than 2, and T by no more than 3;
4. at least as many of the 29 development abstention probes are refused as in the comparison run;
5. the median answer time rises by no more than 5 s.

**Then:** one validation run of the winner against a new validation baseline, 82 records each. It is confirmed if the score is not below the baseline, no subject falls by more than 5 points and X does not rise. Adoption is the owner's decision.

**Noise.** The Ollama update alone moved 46 validation answers by 7.6 points. A 2-point gain on 225 records can still be chance, so the 95% interval is reported with every result, and a pass means "worth confirming", not "proven".

**Version check.** The Ollama version is recorded before and after each run. If it changes, the affected comparison is void.

## 6. Steps, time and approvals

| Step | Time | Approval |
|---|---|---|
| 1. Download the 4B search model | depends on the connection | needed: new model |
| 2. Config, query-speed check, index, search comparison | under 1 h (estimate) | with step 1 |
| 3. Runs A and C, plus B if S1 passes | about 4 h each (the last development run took 3 h 55 min) | needed: over 1 h |
| 4. Probes, marking, result | under 1 h for the probes (estimate), then marking | with step 3 |
| 5. Validation | about 1.5 h per run (estimate), two runs | needed: over 1 h |

If S1 fails and S2 is not wanted, the work stops after step 2.

## 7. Risks

- **Slower app:** the larger model adds waiting time to every question. Limited by the 3 s rule.
- **Memory:** the 4B model needs about 3 GB of RAM next to the app (32 GB installed).
- **Incomplete labels:** a new model may find useful slides that nobody labelled, and score too low for it. Before S1 is stopped on conditions 1–4, the top new unlabelled slides of 20 records are read and reported. Labels are not changed for this test.
- **Vocabulary gap:** the "7-state" slide never uses that name (retrieval-design.md §5i). A larger model may or may not connect them; it is reported separately.
- **Scores are Claude's reading.** Owner scores remain a second reading.

## 8. Decisions needed

1. Approve the plan and its rules.
2. Approve downloading `qwen3-embedding:4b`.

The long answer runs in step 3 are asked for separately, with the search result in hand.
