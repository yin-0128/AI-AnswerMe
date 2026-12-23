# Ingestion Design

**Status:** implemented in Phase 2 (§7); §§1–6 are the plan it was built from
**Evidence base:** lecture-notes audit of 2026-12-04 ([progress log](../logs/progress-log.md))

## 1. Corpus facts (from the audit)

| Subject | Format | Files | Pages/slides | Notable risks |
|---|---|---|---|---|
| `tcpip_internetworking` | PDF (slide exports) | 13 | 822 | Duplicate text runs in `pypdf` output; letter-spaced CLI commands (`m k d i r`); 57,386 embedded micro-images (45,715 in `tcpip_notes_04.pdf`); 1 image-only page (`tcpip_notes_13.pdf` p.35); 130 low-text pages |
| `oosad` | PPTX | 16 | 711 | 111 low-text slides (UML diagrams); 19 tables; 37 grouped shapes; 270 media files incl. EMF; no speaker notes |
| `operating_systems` | PPTX | 12 | 641 | 35 zero-text slides (33 in `os_notes_08.pptx`: pictures and drawn shapes); 113 low-text slides; 21 tables; 129 grouped shapes; 5 SmartArt parts (`os_notes_11.pptx`); WMF/EMF media; 132 slides with speaker notes (60,774+ chars) |

**Update 2026-12-07 (parser benchmark, [ADR-0006](../architecture/architecture-decision-records/ADR-0006-document-parsers.md)):** the TCP/IP "duplicate runs" are real hidden duplicate text layers in the PDFs, plus stray fragments. The "letter-spaced commands" and the garbled text appeared only with `pypdf`; the visible slides are clean. Docling removes both. Docling drops PPTX speaker notes; python-pptx keeps them.

**Implication:** text is extractable for almost all pages. The main risks are **duplicated or garbled text** (TCP/IP) and **meaning held in diagrams** (OOSAD UML, OS figures). OCR is needed for only a handful of pages.

## 2. Pipeline stages

| # | Stage | Output | Notes |
|---|---|---|---|
| 1 | Discover | file list | Only `data/raw/lecture_notes/<subject_id>/` |
| 2 | Validate | pass/fail + reason | Signature matches extension (`%PDF`, ZIP + `[Content_Types].xml` for PPTX); size and page limits; zip-bomb limits ([threat-model.md](../security/threat-model.md)) |
| 3 | Identify | `source_id`, SHA-256 | Per [ADR-0003](../architecture/architecture-decision-records/ADR-0003-raw-data-layout.md); skip unchanged hashes |
| 4 | Parse | raw elements per page/slide | Format-specific parser (§3) |
| 5 | Normalise | cleaned elements | Deterministic, tested rules (§4) |
| 6 | Structure | canonical document | Heading path from slide titles; element order preserved |
| 7 | Chunk | chunks + parent links | Strategies benchmarked (§6) |
| 8 | Quality check | flags | Low-text, zero-text, duplicate-run, letter-spacing, unextracted visuals |
| 9 | Persist + report | `data/processed/…`, `reports/ingestion/…` | Per-file and per-page stats, timings, failures |

## 3. Parser strategy (candidates to benchmark)

**Docling is the lead candidate** (updated 2026-12-06 at the owner's request). Its `DoclingDocument` already matches the canonical representation we need: typed elements (titles, paragraphs, lists, tables with cell structure, pictures with captions), reading order, page numbers and bounding boxes. Docling is not adopted unconditionally, for three reasons:

1. It does not by itself fix the known TCP/IP defects. Duplicated text runs and letter-spaced commands exist in the PDF text layer, which Docling reads for born-digital PDFs. Our normalisation rules (§4) are still needed.
2. Its layout and table models are machine-learned. They usually preserve content well, but they can drop, merge or reorder text. That has to be measured on our files, not assumed.
3. It is a heavy dependency (PyTorch plus model downloads), and the installed PyTorch is CPU-only. Parse time for all 2,174 pages must be measured.

**Benchmark (Phase 2):** a sample of about 30 PDF pages and 30 slides, including the known problem pages (`tcpip_notes_04`, `tcpip_notes_13` p.35, `os_notes_08`, `os_notes_11` SmartArt, OOSAD UML slides). Compare text completeness against the original, duplicate rate, table fidelity, heading detection, speaker-notes capture, run time and memory.

- **PDF:** Docling vs PyMuPDF (`fitz`). PyMuPDF gives text blocks with bounding boxes, is fast and has few dependencies. It is the fallback and the comparison baseline.
- **PPTX:** Docling vs `python-pptx`. With python-pptx, walk shapes recursively, including groups, to read titles, body text, tables and speaker notes. Check whether Docling captures speaker notes and grouped-shape text. If it doesn't, combine the two: Docling for slide structure and python-pptx for notes.
- Any picture, chart or SmartArt that yields no text is recorded as a `figure` element with an `unextracted_visual` flag. It is never silently dropped.
- **Images:**
  - PDF pages are OCR'd by Docling (`do_ocr`).
  - PPTX raster pictures are OCR'd from pptx-0.4 (§8). Tesseract was not needed; RapidOCR is already installed with Docling.
- **Diagrams:** for the MVP, keep the slide title, caption and any text inside shapes. Do not generate diagram descriptions with a vision model in the MVP. Measure how often evaluation questions depend on diagram-only content before deciding.

## 4. Normalisation rules (each needs a unit test)

1. Collapse whitespace; keep line breaks that separate bullets.
2. **De-duplicate repeated text runs** within a page (TCP/IP): drop exact duplicate blocks at the same or overlapping bbox.
3. **Re-join letter-spaced tokens** (`m k d i r` → `mkdir`). Only when every token is a single character and the pattern is unambiguous; flag otherwise.
4. Remove repeated headers/footers (e.g. course banner, slide numbers) detected by frequency across a file's pages.
5. Repair hyphenation at line breaks only when the joined word exists elsewhere in the document.
6. **Never** remove symbols, code, command syntax, protocol names, IP addresses, or notation.

## 5. Decisions

| Decision | Recommendation | Needs |
|---|---|---|
| Are OS speaker notes lecture evidence? | **Decided 2026-12-06: yes, if relevant to the topic content.** Index them as separate `speaker_notes` elements, cited as "slide N (notes)". Relevance filter (deterministic, tested): drop empty or whitespace-only notes, and notes that are pure logistics or boilerplate (e.g. only a slide number, date, or "see lab sheet"). Every dropped note is listed in the ingestion report with its reason, so it can be reviewed. In Phase 2, manually spot-check about 20 kept and all dropped notes. | Done |
| OCR for the ~36 zero-text pages/slides? | **Decided 2026-12-07:** OCR every PPTX raster picture (pptx-0.4, §8) | — |
| Parser choice | **Decided 2026-12-07:** Docling for PDF, our own python-pptx extractor for PPTX ([ADR-0006](../architecture/architecture-decision-records/ADR-0006-document-parsers.md)) | Done |

## 6. Chunking strategies to compare (Phase 2/3)

1. **Slide/page chunk:** one chunk per slide or page, the natural unit for slide decks. Baseline.
2. **Heading-window chunk:** consecutive slides under the same title merged up to a token limit (e.g. 400–600 tokens).
3. **Parent-child:** retrieve on slide-level children, return the parent section as context.

Tables are kept whole within a chunk where possible. Every chunk stores `source_id`, the page/slide range, the heading path, and its `parent_id`.

## 7. Implementation (Phase 2, 2026-12-07)

Run: `python scripts/ingest_corpus.py [--subject <id>] [--force]` (config: `configs/ingestion.json`).

| Stage | Code |
|---|---|
| Discover (allow-list: `data/raw/lecture_notes/<subject>/` only) | `ingestion/pipeline.py::discover_sources` |
| Validate (extension, signature, size, ZIP entry/size limits, macros, symlinks) | `ingestion/file_validation.py` (also used by the DOCX converter) |
| Hash + cache (key = SHA-256 + `config_version/<format version>`) | `ingestion/pipeline.py` |
| Parse PDF (Docling, GPU) → elements | `document_processing/pdf_extractor.py` (`elements_from_docling` is model-free and unit-tested) |
| Parse PPTX → elements | `document_processing/pptx_extractor.py` |
| Notes relevance filter | `document_processing/notes_filter.py` |
| Normalise (whitespace only; leading indentation kept) + same-page de-duplication | `document_processing/normalise.py` |
| Persist + manifest + report | `data/processed/documents/…`, `data/processed/corpus_manifest.json`, `reports/ingestion/<run_id>.{md,json}` |

PPTX specifics:
- **Reading order** is top-to-bottom, then left-to-right (rows within 0.25 in), not z-order.
- **Groups** are recursed.
- **Titles:** from the title placeholder. Otherwise *inferred* from the topmost single-line text box in the top 15% of the slide (flag `title_inferred`; OS decks 06, 09 and 10 use blank layouts).
- **Skipped as boilerplate:** slide-number, footer and date placeholders, and text boxes containing only the slide number.
- **Alt text** is used only if it is a description: at least 3 words, and not a default name or file name such as "Picture 2", "Screen Clipping" or "x.jpg". It is also rejected if it is a file path or an Office auto-generated caption ("Description generated with very high confidence"), since those are often wrong. The raw value is kept in `raw_text`.

**Not implemented (known limitations):**
- No per-file parse timeout, since Docling runs in-process. Size and page limits apply.
- (Resolved in pptx-0.4, §8) No OCR of image-only content.
- **(Resolved in pptx-0.4, §8) Picture placeholders not flagged.** Pictures placed in a PPTX picture placeholder (71 across 12 decks, e.g. the 7-state diagram, `os_notes_02` p32) are skipped by the extractor. No text is lost, but those pages are missing their `figure` element and `has_unextracted_visual` flag.
- Speaker notes are matched to a slide, but not to positions within it.
- The corpus version hashes each file's SHA-256 and its own cache key, so a PPTX-only change gives a new corpus version.

## 8. pptx-0.4: picture placeholders and figure OCR (2026-12-07)

**Owner approval:** OCR of text inside lecture images, as the first step for diagrams. Describing figures with a vision model is a later spike and needs its own approval.

**Changes:**
- Pictures inside picture placeholders are now `figure` elements; before, they were silently skipped.
- Raster pictures (PNG/JPEG/GIF/BMP/TIFF) are OCR'd with **RapidOCR 3.10 on the PyTorch backend, CPU** (`document_processing/image_ocr.py`). This adds no dependency: RapidOCR and its PP-OCR model files were already installed with Docling.
- Each identical image is read once per deck.
- OCR'd figures:
  - `extraction_method = ocr`;
  - text = alt text (if meaningful) + `[Figure text (OCR)]` + one detected line per line;
  - lines kept at score ≥ 0.6.
- Flags:
  - `ocr_text`;
  - `ocr_low_confidence` (mean score < 0.8);
  - `ocr_<status>` for `unsupported_format` (WMF/EMF), `too_large` (> 25 MP, checked from the header before decoding), `too_small` (< 32 px) and `failed`.
  - `unextracted_visual` is kept, because OCR reads words, not arrows or layout.
- A failure never aborts the deck; it is reported as a warning.

**Run** (corpus `a24541bf84af`):
- The 28 PPTX decks took about 9 minutes on CPU (roughly 1 s per unique image).
- 558 PPTX figures, 524 with OCR text. 2 have low confidence, 7 are WMF (unsupported) and 1 is too small.
- Example: `os_notes_02` slide 32 now carries the 7-state labels (New, Ready/Suspend, Blocked/Suspend, Admit, Dispatch, Event Wait, …) and the caption "Figure 3.9 Process State Transition Diagram with Suspend States".

**Effect:** see retrieval-design.md §5b and generation-design.md §3.

**Known limits:**
- OCR line order follows detection order, not the diagram structure.
- Repeated decorative images are OCR'd too.
