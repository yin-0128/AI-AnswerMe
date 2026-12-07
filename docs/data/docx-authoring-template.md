# DOCX Authoring Template Specification

**Status:** Implemented (Phase 1) · **Last updated:** 2026-12-06

Word is the human authoring interface. The converter ([docx-to-jsonl-converter.md](docx-to-jsonl-converter.md)) turns a document that follows this template into [`eval-record/0.1`](data-schema.md#21-evaluation-record-jsonl-one-object-per-subquestion-schema-eval-record01) records. Use **one DOCX per exam paper**.

## 1. Getting a document

Don't build one by hand. Generate it, so the metadata is pre-filled from `configs/evaluation_dataset.json`:

```bash
python scripts/make_docx_template.py --paper UCCD2103_MAY2024 --questions "Q1(a),Q1(b),Q2(a)"
# -> data/evaluation/authoring/UCCD2103_MAY2024.docx  (private, not in Git; never overwritten)
```

A blank reference copy is kept at [templates/eval-paper-template.docx](templates/eval-paper-template.docx).

## 2. Structure

```text
(instructions — anything above PAPER METADATA is ignored)

[Heading 1] PAPER METADATA
  Field | Value: subject_id, course_code, course_title, year, session, paper_id, original_pdf, exam_date

[Heading 1] QUESTION Q1(a)            ← numbering comes ONLY from this heading
  [Heading 2] QUESTION METADATA       Field | Value: marks, question_type, original_page
  [Heading 2] PARENT CONTEXT          shared stem of Q1, or the word "none"
  [Heading 2] QUESTION TEXT           exact transcription (required)
  [Heading 2] QUESTION ASSETS         inline images, caption paragraph under each
  [Heading 2] QUESTION FIGURE TEXT    optional: typed description of what the figure shows
  [Heading 2] RELEVANT LOCATIONS      source_id | pages | relevance
  [Heading 2] REFERENCE ANSWER        paragraphs, lists, simple tables (may be empty in Step A)
  [Heading 2] KEY POINTS              numbered list; optional "(n marks)" at the end
  [Heading 2] EVIDENCE REFERENCES     source_id | page_or_slide | section | supports_points
  [Heading 2] ANSWER ASSETS           inline images, caption paragraph under each
  [Heading 2] VERIFICATION            Field | Value: status, reviewer, date, notes
```

**Not in the document:** `dataset_split`. It comes only from `configs/evaluation_dataset.json`, so there is a single source of truth.

## 3. Rules

| Item | Rule |
|---|---|
| Labels | Upper-case section labels must match exactly. Copy a whole QUESTION block to add one. |
| Numbering | `QUESTION Q1`, `QUESTION Q1(a)`, `QUESTION Q3(b)(ii)` → record IDs `<paper_id>-Q1`, `-Q1A`, `-Q3B-II` |
| Granularity | One block per **independently answerable** subquestion. Tiny linked parts (e.g. five 1-mark items of one table) may stay as one block. |
| Unknown values | Leave empty. **Never** guess marks. An empty mark becomes `null`; `0` means a stated zero. |
| `question_type` | `definition`, `short_answer`, `explanation`, `comparison`, `calculation`, `diagram`, `essay`, `other` |
| Sources | Lecture file name without extension, e.g. `os_notes_04` (also accepted: `os_notes_04.pptx`, `operating_systems:os_notes_04`). It must exist in `data/raw/lecture_notes/<subject>/`. |
| Pages | `12`, `12-14`, `12, 15`. Slide numbers for PPTX, page numbers for PDF. |
| `relevance` | `2` = this location answers the question; `1` = partial or supporting |
| `supports_points` | KEY POINTS numbers **within this question**, e.g. `1, 3`. Numbering restarts at 1 in each question. If Word shows otherwise, run `python scripts/fix_key_point_numbering.py <file>`. |
| Images | PNG/JPG, **In line with text**, only in the ASSETS sections, with one caption paragraph directly under each. Keep editable diagram sources in `data/assets/editable_sources/`. |
| Figure text | Optional section (added 2026-12-07). If the question depends on a figure or table, type what it shows: values, labels, connections, e.g. `Area 1: 50 hosts; Area 2: 27 hosts …` or `D: CPU 0-5 ms, I/O 5-10 ms, …`. Transcribe only; don't interpret or answer. The answer model is text-only, and a student would type the same. The converter warns when QUESTION ASSETS has images but this section is empty. |
| Status | `draft` → `needs_review` → `verified` (needs answer, reviewer and date `YYYY-MM-DD`). Use `insufficient_evidence` when the notes don't cover the question. |

Floating images, equations, text boxes, SmartArt, charts, embedded objects and nested tables are **reported** by the converter as not extracted. Replace them with an inline PNG, or with plain text.
