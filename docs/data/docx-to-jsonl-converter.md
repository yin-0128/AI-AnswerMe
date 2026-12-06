# DOCX → JSONL Converter

**Status:** Implemented (Phase 1) · **Last updated:** 2026-12-06

A deterministic command-line tool for preparing the dataset. It is not a service.

## Usage

```bash
python scripts/convert_docx_to_jsonl.py data/evaluation/authoring/UCCD2103_MAY2024.docx --check  # validate only
python scripts/convert_docx_to_jsonl.py data/evaluation/authoring/*.docx                         # convert
```

| Output | When |
|---|---|
| `data/evaluation/records/<paper_id>.jsonl` (one record per subquestion) | Only if the file has **no errors** |
| `data/evaluation/records/<paper_id>.assets.jsonl` (asset manifest) | Same |
| `data/assets/question_images/`, `answer_images/` `<asset_id>.png/jpg` | Same |
| `reports/conversion/<paper_id>.md` (validation report) | Always, unless `--check` |

The exit code is 1 if any file has errors. Converting an unchanged document gives identical output. Records in `records/` are **not yet the dataset**: they become part of a versioned dataset only after review (see [dataset-governance.md](../evaluation/dataset-governance.md)).

## Building a dataset version

After review, assemble all converted papers into one immutable version:

```bash
python scripts/build_eval_dataset.py --version 0.2 --note "Why this version exists"
```

Before writing anything, the build re-validates every record and checks that:
- record IDs are unique;
- each record's split matches the approved config;
- every asset file exists and is unchanged since conversion;
- something has actually changed since the previous version.

Code: `src/ai_answerme/evaluation/dataset_builder.py`.

## Code

| Module | Role |
|---|---|
| `src/ai_answerme/domain/evaluation.py` | Pydantic models for `eval-record/0.1` and the asset manifest; status rules |
| `src/ai_answerme/evaluation/docx_reader.py` | Input safety checks; ordered paragraphs, tables and inline images; detection of unsupported content |
| `src/ai_answerme/evaluation/docx_converter.py` | Template parsing, record building, validation, export, report |
| `src/ai_answerme/evaluation/docx_template.py` | Template and per-paper document generator |
| `configs/evaluation_dataset.json` | Subjects, papers and approved splits (single source of truth) |

## Validation

**Errors (block output):**
- missing PAPER METADATA or paper_id; paper not in config; subject or course-code mismatch;
- original PDF does not resolve;
- invalid question heading or duplicate record ID;
- empty question text;
- invalid marks, page, question type, status, relevance or date;
- a source or evidence reference that does not resolve to a lecture-note file;
- `supports_points` naming a key point that doesn't exist;
- `verified` without an answer, reviewer or date;
- any schema violation.

**Warnings (reported; output still written):**
- empty reference answer, question type or parent context;
- no relevant locations;
- unsupported content not extracted (floating image, equation, text box, SmartArt, chart, OLE object, content control, nested table, image inside a table, non-PNG/JPG image);
- images outside the ASSETS sections, or without a caption;
- near-duplicate questions within a paper, or across papers (flagged **ACTION REQUIRED** if their splits differ);
- missing sections; stale assets from earlier runs (never deleted automatically).

**Input safety:** only `.docx` is accepted (macro-enabled files are rejected); 50 MiB size limit; ZIP entry-count and uncompressed-size limits; nothing in the document is executed.

## Known limitations

- Page numbers are not checked against the actual page or slide count of the lecture file. That check will use the Phase 2 ingestion manifest.
- Near-duplicate detection is lexical (`difflib` ratio ≥ 0.9). Reworded repeats need human review.
- Word equations, SmartArt and floating images are not converted. They are reported for manual handling.
- A clean conversion is a technical check only. It says nothing about academic correctness.
