# Data Schema

**Status:** Draft v0.1 for review (Phase 0) · **Last updated:** 2026-12-06

These models will be implemented as Pydantic classes in `src/ai_answerme/domain/`. Field changes need a schema version bump and an entry here.

## 1. Production domain (corpus)

Implemented as schema `canonical-doc/0.1` in `src/ai_answerme/domain/corpus.py`. One JSON file per source: `data/processed/documents/<subject_id>/<stem>.json`. Index: `data/processed/corpus_manifest.json` (corpus_version = hash of all source IDs, file hashes and the ingestion config version).

### 1.1 `SourceDocument`

| Field | Type | Notes |
|---|---|---|
| `source_id` | str | `<subject_id>:<filename stem>`, e.g. `oosad:oosad_notes_03` |
| `subject_id` | enum | `tcpip_internetworking` \| `oosad` \| `operating_systems` |
| `source_type` | enum | `lecture_notes` (MVP only) |
| `filename` | str | Original filename |
| `relative_path` | str | Relative to `data/raw/` |
| `sha256` | str | Hash of the original file bytes |
| `file_format` | enum | `pdf` \| `pptx` |
| `page_count` | int | Pages or slides |
| `ingested_at` | datetime | |
| `parser` | str | Parser name, version and device, e.g. `docling 2.156.0 (cuda)`, `python-pptx 1.0.2` |
| `parser_config_version` | str | `config_version` from `configs/ingestion.json`; part of the cache key |
| `pages` | list[PageSummary] | Per page/slide: `chars` (excluding speaker notes), `elements`, `flags` (`zero_text`, `low_text` < 50 chars, `has_unextracted_visual`) |
| `dropped_notes` | list | Speaker notes removed by the relevance filter: `page`, `reason`, `text` (for human review) |
| `warnings` | list[str] | Parser warnings |

### 1.2 `Element` (canonical representation)

| Field | Type | Notes |
|---|---|---|
| `element_id` | str | `<source_id>#p<page>-e<n>` |
| `source_id` | str | |
| `page` | int | 1-based page or slide number |
| `order` | int | Reading order within the page |
| `type` | enum | `title` \| `heading` \| `paragraph` \| `list_item` \| `table` \| `figure` \| `caption` \| `code` \| `equation` \| `speaker_notes` |
| `text` | str | Normalised text (table: Markdown rendering) |
| `raw_text` | str \| null | Pre-normalisation text, for audit |
| `table` | list[list[str]] \| null | Cell grid for tables |
| `heading_path` | list[str] | E.g. `["Process Scheduling", "Round Robin"]` |
| `bbox` | [float×4] \| null | PDF coordinates, if available |
| `extraction_method` | enum | `docling` \| `ocr` \| `pptx_shape` \| `pptx_table` \| `pptx_smartart` \| `pptx_notes` |
| `flags` | list[str] | `unextracted_visual` (picture/chart/diagram; `text` holds alt text or caption if any), `chart`, `hidden_slide`, `deduplicated` (an exact repeat on the same page was removed), `unmapped_label:<docling label>`, `ocr_text` (OCR'd picture text is in `text`), `ocr_low_confidence`, `ocr_unsupported_format`, `ocr_too_large`, `ocr_too_small`, `ocr_failed` (pptx-0.4) |

### 1.3 `Chunk`

Implemented in `domain/corpus.py`; written to `data/processed/chunks/<chunking_config_version>.jsonl`. Strategy: [retrieval-design.md §2](../design/retrieval-design.md#2-chunking-chunk-page-01).

| Field | Type | Notes |
|---|---|---|
| `chunk_id` | str | Deterministic: hash of (`source_id`, element IDs, `chunking_config_version`) |
| `subject_id`, `source_id` | str | Used for filtering |
| `pages` | list[int] | Pages/slides covered |
| `heading_path` | list[str] | |
| `element_ids` | list[str] | Provenance back to elements |
| `parent_id` | str \| null | `<source_id>#p<page>` when a large page is split into parts; null otherwise |
| `text` | str | Text that is indexed |
| `token_count` | int | Whitespace word count for now (approximation, until a model tokenizer is selected) |
| `chunking_config_version` | str | |

### 1.4 `Citation` (in answers)

`chunk_id`, `source_id`, `filename`, `pages`, `heading_path`, `quote` (optional exact span). A citation is **valid** only if its `chunk_id` was in the context given to the model.

## 2. Evaluation domain

### 2.1 Evaluation record (JSONL, one object per subquestion), schema `eval-record/0.1`

Follows CLAUDE.md §9.1, plus `schema_version` and `relevant_locations`:

```json
{
  "schema_version": "eval-record/0.1",
  "record_id": "UCCD2103_MAY2024-Q1A",
  "subject_id": "operating_systems",
  "exam": {"year": 2024, "session": "MAY", "course_code": "UCCD2103", "paper_id": "UCCD2103_MAY2024",
           "original_pdf": "UCCD2103_MAY2024.pdf", "original_pages": [2]},
  "question": {"parent_number": "Q1", "parent_context": null, "subquestion_number": "a",
               "text": "…", "marks": null, "original_page": 2},
  "question_type": "short_answer",
  "relevant_locations": [
    {"source_id": "operating_systems:os_notes_04", "pages": [12, 13], "relevance": 2}
  ],
  "reference_answer": null,
  "key_points": [],
  "evidence": [],
  "visual_assets": [],
  "verification": {"status": "draft", "reviewer": null, "date": null, "notes": null},
  "dataset_split": "development",
  "notes": null
}
```

The example above is illustrative only, not real exam content.

Implemented in `src/ai_answerme/domain/evaluation.py`. `exam` also carries `course_title` and `exam_date`. Records are written to `data/evaluation/records/<paper_id>.jsonl` by the [converter](docx-to-jsonl-converter.md).

Rules:

- `marks`: `null` when unknown. `0` only if the paper states zero.
- `visual_assets`: list of `asset_id`s; details are in the asset manifest (§2.2).
- `question_type` (`null` until set): `definition` \| `short_answer` \| `explanation` \| `comparison` \| `calculation` \| `diagram` \| `essay` \| `other`.
- `relevant_locations`: retrieval ground truth. It can be filled **before** any reference answer exists (Step A in [dataset-governance.md](../evaluation/dataset-governance.md)). `relevance`: 2 means the location contains the answer, 1 means partial or supporting.
- `reference_answer`: `null` or `{"text": str, "content_blocks": [...]}`.
- `key_points`: `[{"point": str, "marks": int|null}]`.
- `evidence`: `[{"source_id", "filename", "page_or_slide", "section", "supporting_points": [str]}]`. Each entry supports specific answer points.
- `verification.status`: `draft` \| `needs_review` \| `insufficient_evidence` \| `verified`. A `verified` record requires a non-empty `reference_answer` and a non-null `reviewer` and `date`.
- `dataset_split`: `development` \| `validation` \| `test` \| `holdout`. `holdout` was added on 2026-12-13 (owner decision). The change is additive, so the schema stays `eval-record/0.1`: every earlier record is still valid. Evaluations refuse `test` and `holdout` unless `--allow-test` is given.

### 2.2 Asset manifest (`data/evaluation/records/<paper_id>.assets.jsonl`)

`asset_id` (e.g. `UCCD2103_MAY2024-Q1A-QIMG-01`), `record_id`, `role` (`question_image` \| `answer_image`), `path` (relative), `caption`, `source` (e.g. original PDF page), `editable_source_path`, `sha256`.

### 2.3 Dataset versioning

Built by `scripts/build_eval_dataset.py` into `data/evaluation/datasets/eval-all-v<MAJOR>.<MINOR>.jsonl`, plus `.assets.jsonl` and `.manifest.json` (counts, SHA-256 hashes, source files, config version). Versions are immutable and must increase. Each build prepends an entry to `data/evaluation/CHANGELOG.md` listing added, changed and removed record IDs and a required note. Per-subject views are filtered from `eval-all` at evaluation time, not stored separately.

**`question.figure_text`** (added 2026-12-07; optional and additive within `eval-record/0.1`):
- Holds the reviewer's typed description of the figures the question depends on, from the QUESTION FIGURE TEXT section. It is `null` when absent.
- Retrieval and generation queries put it between the parent context and the question text, as `Figure (as described): …`.
- It is a transcription, not an answer.
