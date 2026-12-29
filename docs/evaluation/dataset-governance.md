# Evaluation Dataset Governance

**Status:** in use · sections added later carry their own dates

## 1. Situation

- Available: lecture notes for all three subjects, and **15 past-year exam papers without answers**, 5 per subject (2023–2026). They are in `data/raw/past_year_papers/<subject_id>/`, named per [ADR-0003](../architecture/architecture-decision-records/ADR-0003-raw-data-layout.md).
- **14 of the 15 papers are scanned images with no text layer.** Only `UCCD2103_MAY2024.pdf` has text. Questions must be transcribed by hand into the DOCX template. OCR (Tesseract, or Docling's OCR) may be used to pre-fill the text, but a human must check every transcription against the scan. These papers are evaluation inputs, not corpus, so this OCR does not affect the retrieval corpus.
- No official answer schemes, tutorial answers or textbooks exist.

### 1.1 Are 5 papers per subject enough?

Yes for the MVP. A paper typically holds several questions, each with subquestions, so 5 papers should yield far more subquestions than the 10–15 per subject needed for the initial evaluation. Two caveats:

- Exams repeat topics across years. Near-duplicate questions count once for effective size and must share a split. The real number of distinct questions will be lower than the raw count.
- Five papers are few for a **paper-level** test split. The test set is effectively one paper per subject, so test results are indicative only.

Add more papers later if they become available, especially for topics the current papers miss.

So **ground truth is built by the project owner** from the lecture notes. This is the intended design, not a workaround. The system is meant to answer from the notes, so the evaluation measures whether it finds and uses the right parts of them.

## 2. Two-step workflow

### Step A: Retrieval labels (no answers needed; do this first)

For each subquestion:

1. Transcribe the exact question text and metadata into the DOCX template ([docx-authoring-template.md](../data/docx-authoring-template.md)).
2. Find the lecture-note pages or slides that contain the answer and record them in **RELEVANT LOCATIONS** (`relevance` 2 = answers it, 1 = partial or supporting).
3. If no page in the notes covers the question, set status `insufficient_evidence`. These records test whether the system refuses to answer when it should.

Step A alone is enough to run the **Phase 3 retrieval evaluation** (Recall@K, MRR, nDCG).

### Step B: Reference answers

4. Write the reference answer **from the pages identified in Step A**. Add KEY POINTS, with marks if the paper gives them, and EVIDENCE REFERENCES.
5. An AI assistant may draft an answer, but only from the cited note pages, and the record stays `draft` or `needs_review`. An AI-drafted answer is never `verified` without human review.
   - **Tool:** `scripts/fill_docx_drafts.py <drafts.json>` writes the drafts into a **copy**, `data/evaluation/authoring/drafts/<paper_id>.draft.docx`.
   - **Safety:** it fills only empty sections, never changes the status, and leaves the original DOCX untouched.
   - **Review and promote:**
     1. Review the copy in Word: correct it, add diagrams under ANSWER ASSETS, and set the status, reviewer and date yourself.
     2. Replace the original DOCX with the reviewed copy.
     3. Re-run the converter and build a new dataset version.
   - **Notes field:** each draft's VERIFICATION notes say what to check (conflicts in the notes, assumptions, suggested extra locations).
6. The reviewer checks correctness against the notes and sets `verified` with their name and date.

Step B is needed for the **Phase 4 generation evaluation**.

## 3. Pilot targets

| Stage | Size | Purpose |
|---|---|---|
| Pipeline pilot | 3–4 subquestions per subject (9–12 total) | Test template, converter, and metrics end to end |
| Initial evaluation | 10–15 per subject (30–45 total) | First comparisons. Report as indicative, not statistically strong. |
| Later | ~100 if materials allow | |

Include a mix of question types, and at least one `insufficient_evidence` record per subject if one occurs naturally.

## 4. Splits

- `development`: used freely for tuning and debugging.
- `validation`: used to choose between configurations.
- `test`: held out and run rarely. Not used for tuning prompts, retrieval or models.
- `holdout` (owner decision 2026-12-13): older papers kept back after `test` had its one final run (2026-12-10) and `validation` had informed three adoption decisions. Its only use is to **confirm** a change already chosen on development, once per change, under a protocol fixed before the run (as for test, evaluation-framework.md §4b). It is never used to tune or choose. The evaluators refuse it without `--allow-test`.
  - Papers (config 1.4): OOSAD MAY2023, SEP2023, MAY2024; OS MAY2022, DEC2022, DEC2023; TCP/IP APRIL2021, MAY2022, SEP2022, MAY2023, SEP2023.
  - Not used: OOSAD MAY2022 and SEP2022 (to balance the subjects), and OS APRIL2021 and DEC2021. Their numbers depend on each student's index number ("Let X be the last digit…"), so there is no single reference answer.
  - **Repeats:** these papers were labelled after all the others, so a holdout record that repeats a development, validation or test question (the same expected answer, whether worded the same or differently) is excluded. Same wording with new numbers stays, as elsewhere.
- Assign splits **by paper**, so all subquestions from one paper share a split. Duplicate and near-duplicate questions across years go in the same split.
- Split assignments are recorded in each record and frozen per dataset version. Changing them requires approval and a version bump.
- **Approved 2026-12-06** (owner), recorded in `configs/evaluation_dataset.json`, which is the single source of truth. Per subject: 3 papers `development`, 1 `validation`, and the most recent paper as `test`:

  | Subject | development | validation | test |
  |---|---|---|---|
  | OOSAD (UCCD2003) | SEP2024, MAY2025, OCT2025 | DEC2025 | MAY2026 |
  | OS (UCCD2103) | MAY2023, MAY2024, DEC2024 | MAY2025 | DEC2025 |
  | TCP/IP (UCCN2243) | MAY2024, SEP2024, MAY2025 | OCT2025 | MAY2026 |

  Label the test papers **last** and don't use them while tuning. If the converter flags a cross-split near-duplicate (**ACTION REQUIRED**), resolve it before using the dataset: move one of the questions, with approval and a version bump.
- **Cross-split repeats in the validation papers (owner decision 2026-12-10):**
  - **Exact repeats** of a development question are left out of the dataset through `exclusions` in `configs/evaluation_dataset.json` (record ID and reason). The file gives only the kind of repeat and the record it repeats; the full reasons quote exam questions, so they are kept privately in `data/evaluation/exclusion-reasons-1.5.json`. The builder drops them and lists them in the manifest and the CHANGELOG. Their development twins have shaped tuning (for example, the routing rules), so they would inflate validation scores. There are 7. Validation (v0.6): OS MAY2025 Q2A-III and Q5C-I, and TCP/IP OCT2025 Q4A-III. Test (v0.7, owner decision 2026-12-10): OS DEC2025 Q1B-I (repeats validation), TCP/IP MAY2026 Q4A-III (repeats development), Q4B and Q4C (repeat validation). Test questions that repeat a development *or* validation question word for word with the same expected answer are excluded, because both earlier splits informed configuration decisions.
  - **Same wording with new numbers or a new scenario stays in validation, as a documented exception to "near-duplicates share a split".** Solving a familiar question type with new values is what the exams test. There are 11: VLSM, buddy allocation, index blocks, CFS, page-table size, fragmentation, and OOSAD Q4C.
  - The converter still prints its ACTION REQUIRED warning for these 11; the warning is expected.
- **Later development papers that repeat validation or test questions (owner decision 2026-12-11, v0.8, config 1.3):** the six development papers added in v0.8 were labelled after the validation and test papers, so their repeats are excluded from development instead. 19 records are excluded:
  - 8 exact repeats (same wording, same expected answer as a validation question).
  - 11 **borderline** records: the wording differs but the expected answer is the same as, or largely overlaps, a validation or test question (e.g. the same deadlock table with relabelled processes, or the same values given as a hex dump).
  - Development records with the same wording but **new numbers** stay, under the same rule as above; the converter's ACTION REQUIRED warnings for them are expected.
- **Holdout papers (owner decision 2026-12-13, v0.9, config 1.5):** the 11 holdout papers were drafted by Claude and accepted as drafted by kow. 106 of their 272 records are excluded:
  - 75 repeats: the same expected answer as a development, validation or test question, including count-only changes ("list SIX" vs "identify THREE" of the same list).
  - 31 **borderline** records whose expected answer overlaps an earlier one.
  - The 166 remaining records (159 verified, 7 insufficient_evidence) include same-wording-new-numbers records. The converter's ACTION REQUIRED warnings for them are expected. Duplicates *within* the holdout split are allowed.
- **Pilot papers** (generated 2026-12-06): `UCCD2103_MAY2024`, `UCCD2003_MAY2025`, `UCCN2243_MAY2025`, all `development`.

## 5. Leakage prevention

- Exam papers and reference answers are never ingested into the retrieval corpus. Ingestion reads only `data/raw/lecture_notes/`.
- An automated test asserts that no indexed chunk comes from `past_year_papers/`, `evaluation/` or `assets/`.

## 6. Versioning and change control

- Dataset files are versioned (`data/evaluation/datasets/eval-all-v0.1.jsonl`, …) and built only with `scripts/build_eval_dataset.py`. `data/evaluation/CHANGELOG.md` records every change with a reason. **v0.1 (2026-12-06):** 17 Step A pilot records (OOSAD 4, OS 9, TCP/IP 4), all `development`, all `draft`.
- Changing a `verified` answer requires a reason, a new review date and a version bump.
- `data/evaluation/` is excluded from Git because it is derived from private papers. **Back it up separately.**

## 7. Abstention probes (added 2026-12-10)

Only one exam record (TCP/IP Q1C) is `insufficient_evidence`, too few to measure abstention (accuracy-strategy.md S5). Abstention probes fill that gap.

- **What:** questions in a subject's area that the lecture notes do not answer. The correct response to every probe is "the notes do not contain enough evidence".
- **Kinds:**
  - `near_miss`: the subject's topic area, but a fact or method the notes do not contain, such as Peterson's algorithm in OS or OSPF in TCP/IP. Most probes are this kind, because these are the questions where retrieval returns similar-looking slides.
  - `off_course`: general computing outside all three subjects.
  - `other_subject`: covered only in another subject's notes, asked with this subject selected.
- **Not exam questions:** probes are a separate file, `data/evaluation/abstention/probes.jsonl`, with schema `abstention-probe/0.1` (`domain/evaluation.py`, `AbstentionProbe`). They are not mixed into the exam dataset.
- **Authoring:**
  - Claude drafts each probe and checks it by searching every processed lecture-note file for its key terms. Probes whose topic the notes explain are dropped.
  - Each probe records what the notes lack and the three closest slides found by the default retriever.
  - The owner confirms each probe (`verified`) or rejects it (`rejected`, kept in the file but never run). Status `needs_review` until then.
- **Splits:** about 60% development, 30% validation and 10% test per subject, assigned with a fixed seed per subject and kind. The test probes are held out like the test papers (`scripts/eval_abstention.py` refuses them without `--allow-test`).
- **Measuring:**
  - `scripts/eval_abstention.py` reports missed abstentions (answered anyway) by subject, kind and route.
  - False abstentions on answerable questions are measured on the exam dataset with `scripts/eval_generation.py`.
  - An abstention change is judged on both numbers.
- **Corpus changes:** if new lecture notes are approved, re-check every probe against them; a probe the new notes answer is rejected with a reason.
