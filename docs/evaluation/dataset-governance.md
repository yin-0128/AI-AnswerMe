# Evaluation Dataset Governance

**Status:** Draft for review (Phase 0) · **Last updated:** 2026-12-06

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
- Assign splits **by paper**, so all subquestions from one paper share a split. Duplicate and near-duplicate questions across years go in the same split.
- Split assignments are recorded in each record and frozen per dataset version. Changing them requires approval and a version bump.
- **Proposed** (needs owner approval before any labelling uses it), per subject: 3 papers `development`, 1 `validation`, 1 `test`. The test paper should be the **most recent** one (e.g. MAY2026 or DEC2025). That best reflects future exams, and it should be labelled last, so it is not looked at while the system is being tuned. Revisit after the near-duplicate check: a test question that repeats a development question moves with its group.

## 5. Leakage prevention

- Exam papers and reference answers are never ingested into the retrieval corpus. Ingestion reads only `data/raw/lecture_notes/`.
- An automated test asserts that no indexed chunk comes from `past_year_papers/`, `evaluation/` or `assets/`.

## 6. Versioning and change control

- Dataset files are versioned (`eval-all-v0.1.jsonl`, …). `data/evaluation/CHANGELOG.md` records every change with a reason.
- Changing a `verified` answer requires a reason, a new review date and a version bump.
- `data/evaluation/` is excluded from Git because it is derived from private papers. **Back it up separately.**
