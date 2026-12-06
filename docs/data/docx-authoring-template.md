# DOCX Authoring Template Specification

**Status:** Draft for review (Phase 0; template file is created in Phase 1) · **Last updated:** 2026-12-06

Word is the human authoring interface. The DOCX→JSONL converter (Phase 1) turns a document that follows this template into [`eval-record/0.1`](data-schema.md#21-evaluation-record-jsonl-one-object-per-subquestion-schema-eval-record01) records. Use **one DOCX per exam paper**. Name it `<paper_id>.docx`.

## 1. Document structure

```text
[Heading 1] PAPER METADATA
  Two-column table: Field | Value
    subject_id | course_code | course_title | year | session | paper_id |
    original_pdf | exam_date | dataset_split

[Heading 1] QUESTION Q1(a)            ← one block per independently answerable subquestion
  [Heading 2] QUESTION METADATA
    Table: parent_number | subquestion_number | marks | question_type | original_page
  [Heading 2] PARENT CONTEXT          (shared stem text for Q1, or "none")
  [Heading 2] QUESTION TEXT           (exact transcription)
  [Heading 2] QUESTION ASSETS         (inline images only; one caption paragraph under each)
  [Heading 2] RELEVANT LOCATIONS      Table: source_id | pages | relevance (1|2)
  [Heading 2] REFERENCE ANSWER        (may be empty while status = draft)
  [Heading 2] KEY POINTS              Numbered list; optional "(n marks)" suffix
  [Heading 2] EVIDENCE REFERENCES     Table: source_id | page_or_slide | section | supports_points
  [Heading 2] ANSWER ASSETS           (inline images; caption under each)
  [Heading 2] VERIFICATION            Table: status | reviewer | date | notes
```

## 2. Rules

- Labels must match exactly, in upper case. The converter matches them literally.
- Leave a value cell **empty** when unknown. Never write `0` or a guessed value.
- `marks` is only what the paper states.
- `supports_points` refers to KEY POINTS numbers, e.g. `1, 3`.
- Images must be **inline** (not floating), PNG or JPG. Floating images, text boxes, SmartArt, equations and embedded objects are reported by the converter as unsupported, never silently dropped.
- Diagrams drawn for answers: keep the editable `.drawio`/`.pptx` in `data/assets/editable_sources/`, and paste an exported PNG inline.
- Status rules: `verified` requires a reference answer, a reviewer and a date. Use `insufficient_evidence` when the lecture notes don't cover the question. In that case, write what the notes *do* say, or leave the answer blank.

## 3. Converter output

`data/evaluation/<paper_id>.jsonl` holds the records. Extracted images go to `data/assets/question_images/` and `answer_images/` with stable asset IDs. The validation report goes to `reports/conversion/<paper_id>.md`. A clean conversion does not mean the answers are academically correct.
