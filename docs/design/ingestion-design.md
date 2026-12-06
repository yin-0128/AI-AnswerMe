# Ingestion Design

**Status:** Draft for review (Phase 0) · **Last updated:** 2026-12-06
**Evidence base:** lecture-notes audit of 2026-12-04 ([progress log](../logs/progress-log.md))

## 1. Corpus facts (from the audit)

| Subject | Format | Files | Pages/slides | Notable risks |
|---|---|---|---|---|
| `tcpip_internetworking` | PDF (slide exports) | 13 | 822 | Duplicate text runs in `pypdf` output; letter-spaced CLI commands (`m k d i r`); 57,386 embedded micro-images (45,715 in `tcpip_notes_04.pdf`); 1 image-only page (`tcpip_notes_13.pdf` p.35); 130 low-text pages |
| `oosad` | PPTX | 16 | 711 | 111 low-text slides (UML diagrams); 19 tables; 37 grouped shapes; 270 media files incl. EMF; no speaker notes |
| `operating_systems` | PPTX | 12 | 641 | 35 zero-text slides (33 in `os_notes_08.pptx`: pictures and drawn shapes); 113 low-text slides; 21 tables; 129 grouped shapes; 5 SmartArt parts (`os_notes_11.pptx`); WMF/EMF media; 132 slides with speaker notes (60,774+ chars) |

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

- **PDF:** PyMuPDF (`fitz`) is the primary candidate: page-level text blocks with bounding boxes allow de-duplication of overlapping runs and title detection by font size. Compare against `pdfplumber` and Docling on a sample of about 30 pages that includes the known problem pages.
- **PPTX:** `python-pptx`. Walk shapes recursively, including groups, to read titles, body text, tables (kept as row/column structure) and speaker notes. Record any picture, chart or SmartArt as a `figure` element with an `unextracted` flag. Docling is the comparison.
- **Image-only pages/slides:** Tesseract OCR (not yet installed) is a candidate, applied only to pages flagged zero-text. OCR output carries `extraction_method = ocr` and a lower confidence.
- **Diagrams:** for the MVP, keep the slide title, caption and any text inside shapes. Do not generate diagram descriptions with a vision model in the MVP. Measure how often evaluation questions depend on diagram-only content before deciding.

## 4. Normalisation rules (each needs a unit test)

1. Collapse whitespace; keep line breaks that separate bullets.
2. **De-duplicate repeated text runs** within a page (TCP/IP): drop exact duplicate blocks at the same or overlapping bbox.
3. **Re-join letter-spaced tokens** (`m k d i r` → `mkdir`). Only when every token is a single character and the pattern is unambiguous; flag otherwise.
4. Remove repeated headers/footers (e.g. course banner, slide numbers) detected by frequency across a file's pages.
5. Repair hyphenation at line breaks only when the joined word exists elsewhere in the document.
6. **Never** remove symbols, code, command syntax, protocol names, IP addresses, or notation.

## 5. Open decisions

| Decision | Recommendation | Needs |
|---|---|---|
| Are OS speaker notes lecture evidence? | **Yes.** They are lecturer-authored content in the notes file. Index them as separate elements of type `speaker_notes`, cited as "slide N (notes)" | User approval |
| OCR for the ~36 zero-text pages/slides? | Defer until evaluation questions show a need; report them as unextracted | Install Tesseract if adopted |
| Parser choice | Decide after the §3 sample benchmark | Benchmark results |

## 6. Chunking strategies to compare (Phase 2/3)

1. **Slide/page chunk:** one chunk per slide or page, the natural unit for slide decks. Baseline.
2. **Heading-window chunk:** consecutive slides under the same title merged up to a token limit (e.g. 400–600 tokens).
3. **Parent-child:** retrieve on slide-level children, return the parent section as context.

Tables are kept whole within a chunk where possible. Every chunk stores `source_id`, the page/slide range, the heading path, and its `parent_id`.
