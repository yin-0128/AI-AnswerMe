# ADR-0006: Document parsers: Docling for PDF, python-pptx for PPTX

- **Status:** Proposed. Awaiting owner approval (2026-12-07).
- **Evidence:** parser benchmark spike, `scripts/benchmarks/parser_benchmark.py`. Run 2026-12-07 on 20 PDF pages and 21 slides, covering known problem pages and pages labelled relevant in `eval-all-v0.2`. Outputs are in `reports/benchmarks/parsers-2026-12-07/` (private). Selected pages were checked visually against rendered images.

## Results

| Question | PyMuPDF (PDF) | Docling (PDF) | python-pptx (PPTX) | Docling (PPTX) |
|---|---|---|---|---|
| Duplicated text-layer runs (TCP/IP) | **Present**: 64 duplicate lines in 20 pages | **Removed**: none in text (only repeated `<!-- image -->` markers) | n/a | n/a |
| Hidden fragment text (e.g. `th / t / l / i l / k d` on `tcpip_notes_10` p.32) | Present | **Removed**; output matched the rendered slide exactly | n/a | n/a |
| Letter-spaced commands (`m k d i r`) | 2 runs | 0 | n/a | n/a |
| Headings / lists / tables | Plain text; columns interleaved | Headings, lists, tables as Markdown; real tables found (e.g. `tcpip_notes_11` p.40) | Titles via placeholder; cell grid available | Clean Markdown tables |
| Reading order | Columns interleaved | Content complete, but the heading was misplaced on a 2-column slide (`tcpip_notes_09` p.16) | Shape order; title identifiable | **Title emitted last** on some slides (`os_notes_02` p.32) |
| Speaker notes | n/a | n/a | **Captured** | **Not captured** |
| Image-only content (`tcpip_notes_13` p.35 diagram; `os_notes_08` picture slides) | Nothing | Nothing (OCR did not trigger) | Nothing | Nothing |
| Speed (CPU, PyTorch CPU build) | ~0.01 s/page | **~4–5 s/page** (e.g. 40 pages in 188 s) | <0.1 s/file | <1–5 s/file |

**Correction to the 2026-12-04 audit:** the "garbled" and "letter-spaced" TCP/IP text came from the `pypdf` library and from hidden duplicate text layers in the PDFs. It does not appear in the visible slides.

## Proposed decision

1. **PDF (TCP/IP): Docling.** It is clearly better on our main risk (duplicated or hidden text). Its structured output (headings, lists, tables, page numbers) maps directly onto our canonical representation.
2. **PPTX (OOSAD, OS): python-pptx extractor of our own.** It is fast and deterministic, captures speaker notes (required by the 2026-12-06 decision), identifies the title placeholder reliably, and exposes the full table cell grid. Docling's PPTX backend adds formatting but drops notes and sometimes misorders titles.
3. **Image-only pages and slides:** recorded as `figure` elements with the `unextracted_visual` flag and listed in the ingestion report. OCR is deferred until evaluation shows that a relevant answer lives only in an image.
4. **Speed:** a full TCP/IP parse is about 822 pages × 4–5 s ≈ **1 hour on CPU**. Results are cached per file by SHA-256, so only changed files are re-parsed. A CUDA build of PyTorch (RTX 4060) may cut this a lot, but that has not been measured yet.

## Consequences

- Two parsers to maintain, behind one canonical-representation interface.
- Docling adds a heavy dependency tree (PyTorch, transformers, models), already installed in `.venv` for the spike. It goes into `pyproject.toml` only after approval.
- The PPTX extractor needs tests for grouped shapes, tables, titles and notes, and for the relevance filter on notes.
- Revisit if Docling releases notes support for PPTX, if GPU timing changes the speed trade-off, or if evaluation shows image-only content matters.
