# Progress Log

## 2026-12-02 — Phase 0 (Discovery & Repository Architecture Setup)

- **Completed:**
  - Read `CLAUDE.md` master instructions thoroughly.
  - Inspected initial workspace files (`41` lecture notes: `13` PDFs for `tcpip_internetworking`, `16` PPTX for `oosad`, `12` PPTX for `operating_systems`; `68` ASR transcript JSONs across the 3 subjects; `0` past-year papers present yet).
  - Evaluated transcript quality across all 3 subjects: identified heavy ASR distortion of technical terms, lack of timestamps/slide provenance, and extensive classroom logistics/lab walkthrough noise; recommended excluding transcripts from the MVP baseline corpus while keeping them archived.
  - Created full repository folder structure (`docs/`, `src/ai_answerme/`, `scripts/`, `data/`, `tests/`, `reports/`, `.gitignore`, `.env.example`, `README.md`, `pyproject.toml`).
- **Pending user confirmation:**
  - Confirm transcript exclusion for MVP baseline, new file organization/naming under `data/raw/`, and readiness to continue Phase 0 planning documents (`docs/architecture/`, ADRs, data schema, threat model, evaluation framework).

## 2026-12-04 — Phase 0 (Hardware Verification & Corpus Audit)

- **User confirmed:** Exclude `supplementary_transcripts/` from the MVP corpus; keep current folder layout and file names; proceed with Phase 0 discovery.
- **Hardware & Runtime Verified:**
  - OS: `Windows-10-10.0.26300-SP0` | Python: `3.10.11` | Git: `2.53.0`
  - CPU: `AMD Ryzen 5 5600G` (12 logical processors) | RAM: `31.79 GB` (`21.67 GB` available)
  - GPU: `NVIDIA GeForce RTX 4060` (`8,188 MiB` VRAM total, `6,666 MiB` free, driver `617.42`)
  - Disk: `205.3 GB` free / `930.5 GB` total
  - Ollama CLI: `0.30.11` (not currently running/reachable from sandbox); Docker & Tesseract: not installed in PATH; `torch 2.12.1+cpu` installed; `fitz`/`pdfplumber`/`pptx`/`docling` not yet installed.
- **Lecture Notes Audit (`41` files, `2,174` pages/slides):**
  - `tcpip_internetworking` (`13` PDFs, `822` pages): slide-exported text PDFs (`821/822` pages have text; `1` zero-text image page in `tcpip_notes_13.pdf` p.35; `130` low-text `<50` chars). Key risks: duplicate text runs (`pypdf` prints repeated titles/bullets/commands), letter-spaced CLI commands (`m k d i r`), and `57,386` embedded micro-images (`45,715` in `tcpip_notes_04.pdf`).
  - `oosad` (`16` PPTXs, `711` slides): `0` zero-text slides, `111` low-text slides (UML diagrams), `19` tables, `37` grouped shapes, `270` media files (`.png`, `.jpg`, `.jpeg`, `.emf`), `0` speaker notes.
  - `operating_systems` (`12` PPTXs, `641` slides): `35` zero-text slides (`33` in `os_notes_08.pptx` containing pictures + grouped/drawn shapes), `113` low-text slides, `21` tables, `129` grouped shapes, `5` SmartArt parts (`os_notes_11.pptx`), `234` media files (`.png`, `.jpeg`, `.wmf`, `.emf`, `.tmp`), `132` slides with non-empty speaker notes (`60,774+` chars).
- **Pending user confirmation:**
  - Confirm Phase 0 discovery findings and approve drafting Phase 0 planning documents (`docs/architecture/`, ADRs, `docs/data/`, `docs/security/`, `docs/evaluation/`).

## 2026-12-06 — Phase 0 (Review of prior work + planning documents)

- **Reviewed prior (Gemini) session work:** corpus counts and file layout match the 2026-12-04 audit (13 PDF + 16 PPTX + 12 PPTX lecture notes; 68 transcripts; `past_year_papers/` empty). Scaffold, `pyproject.toml`, README and `.env.example` are sound.
- **Fixed:** `.gitignore` (see fix log); removed stale `raw_notes/` and `raw_transcriptions/` entries; `data/evaluation/*` now private by default; added `.gitattributes` (LF normalisation); README setup section.
- **Git:** initialised local repository on `main`; initial scaffold commit. Verified with `git check-ignore` that raw notes, processed data, evaluation data, `.env` and reports are ignored, and that `.gitkeep` placeholders are tracked.
- **User approved** drafting the Phase 0 documents. Created:
  - `docs/architecture/problem-statement.md` (incl. MVP acceptance criteria), `system-architecture.md`
  - ADR-0001 modular monolith (accepted), ADR-0002 exclude transcripts (accepted), ADR-0003 raw data layout and Git policy (accepted), ADR-0004 local model runtime (proposed), ADR-0005 vector store (proposed)
  - `docs/design/ingestion-design.md`, `docs/data/data-schema.md` (eval-record/0.1), `docs/data/docx-authoring-template.md`
  - `docs/evaluation/evaluation-framework.md`, `dataset-governance.md`
  - `docs/security/threat-model.md`, `docs/development/development-workflow.md`
- **User clarified:** only lecture notes are present; exam papers are available **without answers**. Documented a two-step workflow: (A) label relevant lecture pages per question for retrieval evaluation; (B) human-authored, human-verified reference answers for generation evaluation.
- **Open decisions (need user input):**
  1. Include OS speaker notes (132 slides) as cited evidence? Recommendation: yes, as `speaker_notes` elements.
  2. Review and approve the Phase 0 documents (exit condition for Phase 0).
  3. Place exam papers in `data/raw/past_year_papers/<subject_id>/` (proposed naming `<prefix>_exam_<YYYY>_<session>.pdf`).
- **Next:** Phase 1: create the Word template and implement the DOCX→JSONL converter with tests; begin Step A labelling of 3–4 subquestions per subject.

## 2026-12-06 (later) — Owner decisions, exam papers, backup

- **Exam papers placed:** 15 PDFs, 5 per subject (OOSAD `UCCD2003`, OS `UCCD2103`, TCP/IP `UCCN2243`; 2023–2026). Original naming `<COURSECODE>_<MONTH><YYYY>.pdf` kept and recorded in ADR-0003, with `paper_id` and `record_id` conventions. **Finding:** 14/15 papers are scanned images with no text layer (`pypdf` check); only `UCCD2103_MAY2024.pdf` has text. Questions will be transcribed manually, optionally with OCR pre-fill and human checking.
- **Decided (owner):** OS speaker notes are included as `speaker_notes` evidence if relevant to topic content. A deterministic relevance filter applies, and dropped notes are reported (ingestion-design §5).
- **Changed (owner request):** Docling promoted to lead parser candidate. It still has to pass the Phase 2 sample benchmark against PyMuPDF and python-pptx (ingestion-design §3).
- **Proposed (needs approval):** splits per subject are 3 papers `development`, 1 `validation`, 1 `test` (most recent paper) (dataset-governance §4).
- **Backup tool:** `src/ai_answerme/storage/backup.py` + `scripts/backup_data.py` (verified ZIP with SHA-256 manifest, keeps newest N, refuses destinations inside the project). 5 unit tests pass. First backup written to `C:/Users/User/OneDrive/AI-AnswerMe-backups/` (58.4 MiB, 137 files, `testzip` clean).
- **Docs:** new `docs/operations/setup-and-deployment.md` (per-phase install list, backup); README course codes; `.env.example` `BACKUP_DIR`; `pytest` `pythonpath = ["src"]`.
- **Next:** owner approves the split proposal, then Phase 1 (Word template and DOCX→JSONL converter).

## 2026-12-06 — Phase 1 (Word template + DOCX→JSONL converter)

- **Approved (owner):** paper-level splits, recorded in `configs/evaluation_dataset.json` (single source of truth; the DOCX no longer carries `dataset_split`).
- **Implemented:**
  - `domain/evaluation.py`: Pydantic `eval-record/0.1` and asset-manifest models; `verified` requires answer, reviewer and date.
  - `evaluation/docx_reader.py`: DOCX safety checks (extension, size, ZIP limits, macros); ordered blocks; inline PNG/JPG extraction; unsupported content reported, never dropped.
  - `evaluation/docx_converter.py`: template parsing, record building, lecture-note and exam-PDF path resolution, cross-record checks (duplicate IDs, near-duplicates within and across papers, cross-split ACTION REQUIRED), outputs written only when error-free, Markdown report.
  - `evaluation/docx_template.py` + `scripts/make_docx_template.py`: per-paper documents with metadata pre-filled; `scripts/convert_docx_to_jsonl.py` CLI (`--check` mode).
  - Dependencies added: `pydantic>=2.14,<3`, `python-docx>=1.2,<2`. Project `.venv` created (`pip install -e .[dev]`).
- **Tests:** 38 passed (33 new: models, converter happy path, 9 parametrised field errors, verification rules, duplicates, unknown paper/subject, unsupported content, image association, near-duplicates, input rejection, template round-trip). Mutation check: disabling the near-duplicate rule or the key-point reference check makes the corresponding test fail. Ruff lint and format clean.
- **End-to-end with real folders (`--check`):** a filled synthetic document resolved `os_notes_04` and `UCCD2103_MAY2024.pdf` from `data/raw`, and flagged a non-existent `os_notes_99`. The generated pilot templates fail only on "QUESTION TEXT is empty", as expected. A PDF input is rejected.
- **Pilot authoring documents generated** (private, `data/evaluation/authoring/`): `UCCD2103_MAY2024`, `UCCD2003_MAY2025`, `UCCN2243_MAY2025`, each with Q1(a), Q1(b), Q1(c), Q2(a) placeholder blocks. The owner adjusts headings to each paper's real numbering. `UCCD2103_MAY2024` has 5 questions with about 30+ subquestions, which confirms 5 papers per subject is ample.
- **Docs:** `docx-authoring-template.md` (rewritten to match implementation), new `docx-to-jsonl-converter.md`, `data-schema.md`, `dataset-governance.md` (approved split table, pilot papers).
- **Known limitations:** page numbers not yet checked against lecture-file page counts (needs the Phase 2 ingestion manifest); lexical near-duplicate detection only; equations, SmartArt and floating images are reported, not converted.
- **Next:** owner fills the pilot documents (Step A first: question text + relevant locations; 3–4 subquestions per subject) and runs the converter. Then add a dataset-assembly step (`eval-all-v0.1.jsonl` + CHANGELOG) to finish the Phase 1 exit condition.

## 2026-12-06 — Phase 1 pilot dataset v0.1

- **Owner authored** Step A pilot labels in 3 development papers. Converter `--check`: 0 errors. Warnings: empty reference answers (expected for Step A) and one empty `question_type` (`UCCD2103_MAY2024-Q1C-I`).
- **Extra checks beyond the converter:** every relevant page or slide exists in its file (PPTX slide counts via ZIP; `tcpip_notes_01` 91 pages, `tcpip_notes_02` 102 pages); no page is labelled both relevance 1 and 2 in the same record. Note: `UCCD2103_MAY2024-Q1C-III` has only relevance-1 locations (owner to confirm).
- **Converted:** 17 records and 11 question images into `data/evaluation/records/`; reports in `reports/conversion/`.
- **Implemented:** `evaluation/dataset_builder.py` + `scripts/build_eval_dataset.py`. Immutable, increasing versions; re-validation; approved-split check; asset existence and SHA-256 check; diff vs the previous version; manifest; CHANGELOG entry with a required note. 6 new tests; the suite has 44 passing. Fixed tests that read UTF-8 files with the Windows default encoding.
- **Built `eval-all-v0.1`:** 17 records (OOSAD 4, OS 9, TCP/IP 4), all development and draft, 17/17 with relevant locations, 0 with reference answers.
- **Phase 1 exit condition:** author → convert → validate → build is working end to end on real papers. The remaining part is the owner's review of the v0.1 records.
- **Next:** Phase 2, ingestion baseline. Start with the parser benchmark (Docling vs PyMuPDF/python-pptx) on the known problem pages, so retrieval can be evaluated against v0.1.

## 2026-12-07 — Dataset v0.2; repository pushed

- Owner set `question_type = explanation` for `UCCD2103_MAY2024-Q1C-I`. `Q1C-III` stays with relevance-1 locations only: the owner found no slide that directly covers the simple batch execution pattern. That makes it a useful partial-coverage case for evaluation.
- Rebuilt as `eval-all-v0.2` (17 records; 1 changed vs v0.1).
- Pushed `main` to the private GitHub repository `yin-0128/AI-AnswerMe`. Verified before the push: no course materials, evaluation data or `.env` are tracked.

## 2026-12-07 — Phase 2 start: parser benchmark (spike)

- Installed into `.venv` for the spike (not yet in `pyproject.toml`): docling 2.156.0 (+ torch 2.14.1 CPU, transformers, rapidocr), pymupdf 1.28.2, python-pptx 1.0.2.
- Spike `scripts/benchmarks/parser_benchmark.py`: 20 PDF pages and 21 slides (known problem pages + `eval-all-v0.2` relevant pages). Rendered problem pages were checked visually.
- **Findings:** Docling removes hidden duplicate and fragment text in the TCP/IP PDFs (output matched rendered slides). PyMuPDF keeps them (64 duplicate lines). The audit's letter-spacing and garbled text were `pypdf` artifacts. Docling drops PPTX speaker notes and sometimes emits the slide title last; python-pptx captures notes and titles. Neither parser extracts image-only content. Docling on CPU takes ~4–5 s per PDF page (~1 h for all TCP/IP notes).
- **Proposed ADR-0006:** Docling for PDF, our own python-pptx extractor for PPTX, image-only content flagged as unextracted, per-file caching by hash. **Awaiting owner approval.**

## 2026-12-07 — ADR-0006 accepted; GPU enabled for Docling

- **Owner approved** ADR-0006: Docling for PDF, own python-pptx extractor for PPTX. Dependencies declared: `docling`, `python-pptx` (runtime); `pymupdf` (optional `bench` extra).
- **GPU:** installed `torch 2.14.1+cu130` + `torchvision 0.29.1+cu130` (no CUDA build of torchvision 0.29.2 exists; 0.29.1 verified with a GPU `nms` call). First attempt failed cleanly (no package changed).
- **Timing** (`scripts/benchmarks/docling_speed.py`, `tcpip_notes_02` pp.62–101, warmed up): CPU 4.86 s/page vs CUDA 0.65 s/page (≈7.5×), peak VRAM 1,239 MiB. Outputs 22,592 vs 22,593 chars. A full TCP/IP parse is estimated at ~9 min on GPU.
- **Next:** implement the ingestion pipeline: canonical models, PPTX extractor, Docling PDF adapter, file validation, hash cache, notes relevance filter, ingestion report, tests.

## 2026-12-07 — Phase 2: ingestion pipeline implemented and run on all lecture notes

- **Implemented** (see `docs/design/ingestion-design.md` §7): canonical models `canonical-doc/0.1` (`domain/corpus.py`); file validation shared with the DOCX converter; Docling PDF adapter (GPU, CPU fallback); own python-pptx extractor (reading order, groups, tables, SmartArt, inferred titles, alt text); speaker-notes relevance filter; conservative normalisation; per-file hash cache; corpus manifest; Markdown + JSON ingestion report. Command: `python scripts/ingest_corpus.py`.
- **Inspection-driven fixes** (pptx-0.2, pptx-0.3): titles inferred on blank-layout OS decks (147 slides); slide-number text boxes skipped; default, file-name, file-path and Office auto-generated alt text ignored. See fix log.
- **Final run** (`20261207-012128`, config `ingest-0.1`, pdf-0.1, pptx-0.3): 41/41 files OK (13 PDF cached, 28 PPTX parsed), 2,174 pages/slides, 9,220 elements, corpus version `5c9e1a59c3de`. 63 zero-text pages (33 in `os_notes_08`), 1,632 visuals without text, 10 speaker notes dropped (all checked: logistics only), 122 kept. 5 figures keep alt text, all real descriptions.
- **Checks:** a PDF re-parse with `--force` gave identical output for 13/13 files (deterministic). Docling removed the hidden duplicate text layers in the TCP/IP PDFs; 0 letter-spaced runs; 18 residual duplicate lines across 822 pages.
- **Tests:** 77 passed; ruff clean.
- **Known limitations:** no OCR of image-only slides/pages; no per-file parse timeout; 8 OS elements before a deck's first title have no heading.
- **Next (needs approval):** Phase 3: structure-aware chunking and a retrieval baseline (BM25 first, then dense), evaluated on `eval-all-v0.2` relevant locations.

## 2026-12-07 — Phase 3 start: chunking and BM25 retrieval baseline

- **Implemented** (see `docs/design/retrieval-design.md`):
  - `Chunk` model;
  - page/slide chunking `chunk-page-0.1` with a heading prefix, split at element boundaries above 300 words;
  - BM25 (in-house, no new dependency), with a tokenizer that keeps IP/CIDR and dotted or hyphenated terms;
  - retrieval metrics (Hit@K, page-level Recall@K, Precision@K, MRR, nDCG@10);
  - an experiment runner (`scripts/eval_retrieval.py`) that writes self-describing reports. The test split is refused by default.
- **Baseline** `retrieval-0.1` on `eval-all-v0.2`, development split, 17 records, corpus `5c9e1a59c3de`, 2,122 chunks:
  - Hit@10 0.588, Recall@20 0.542, MRR 0.311, nDCG@10 0.298;
  - MRR by subject: OOSAD 0.833, OS 0.148, TCP/IP 0.156;
  - query p50 ~4 ms.
- **Ablation** `retrieval-0.1-noctx` (no parent context): MRR 0.280, so the parent context is kept.
- These are pilot-sized results: indicative only.
- **Main failure causes:**
  - questions depend on a figure in the exam paper;
  - wording mismatch (the case for dense retrieval);
  - diagram slides with few words;
  - Symbol-font arrows (`U+F0AE`) not normalised during ingestion.
- **Tests:** 90 passed; ruff clean.
- **Next (needs approval):** a dense-retrieval experiment (embedding model and runtime choice, ADR-0004), then hybrid with RRF if justified.

## 2026-12-07 — Phase 3: dense and hybrid retrieval experiments

- **Owner approved** Ollama + Qwen3-Embedding for dense retrieval. Pulled `qwen3-embedding:0.6b` (digest `ac6da0dfba84`, Q8_0, 1024 dimensions). It runs 100% on the GPU and uses about 2.4 GB VRAM.
- **Implemented:**
  - Ollama embedder: standard library HTTP client, no new dependency;
  - embedding cache keyed by chunk-text hash;
  - dense exact-cosine index (numpy);
  - Reciprocal Rank Fusion (RRF) hybrid;
  - a retriever factory from config;
  - 9 tests with a deterministic fake embedder.
- **Results** on `eval-all-v0.2`, development split, 17 records:

  | Config | MRR | Hit@5 | Recall@20 | nDCG@10 | Query p50 |
  |---|---|---|---|---|---|
  | `retrieval-0.1` BM25 | 0.311 | 0.471 | 0.542 | 0.298 | ~5 ms |
  | `retrieval-0.2-dense` | 0.495 | 0.588 | 0.600 | 0.416 | 136 ms |
  | `retrieval-0.3-hybrid` (RRF) | 0.367 | 0.529 | 0.599 | 0.380 | 170 ms |

  - Dense is better on 6 records and worse on 2.
  - Six figure- or diagram-dependent records are not found in the top 10 by any retriever.
  - Pilot-sized: indicative only.
- **Benchmarks:**
  - a cold embedding of the corpus takes 54 s;
  - GPU re-embedding is not bit-exact (max difference 0.007), so results reproduce exactly from the cache.
- **Evidence notes added** to ADR-0004 (runtime, VRAM) and ADR-0005 (recommend no vector database for the MVP). Both stay *Proposed*.
- **Tests:** 99 passed; ruff clean.
- **Next (owner decisions):**
  - make dense the default retriever?
  - accept ADR-0005 "no vector store"?
  - label more questions (Step A) so the validation split can be used;
  - then Phase 4 grounded generation.

## 2026-12-07 — Owner decisions: dense default, no vector database

- **Default retriever:** dense `retrieval-0.2-dense` is now `configs/retrieval.json`. The BM25 baseline moved to `configs/experiments/retrieval-0.1-bm25.json`.
- **Vector store:** ADR-0005 accepted. No vector database for the MVP; numpy exact search plus the `.npz` cache. `QDRANT_*` removed from `.env.example`.

## 2026-12-07 — Step B: draft reference answers for the 17 pilot records

- **Owner asked** Claude to draft the answers, and approved pulling the answer models (`qwen3:8b`, `qwen3:4b`).
- **Tool.** New `evaluation/docx_drafts.py` and `scripts/fill_docx_drafts.py`, with 4 tests. The tool writes into a copy, `data/evaluation/authoring/drafts/<paper>.draft.docx`, fills only empty sections and never changes the status. Draft content is private (`drafts.json`, git-ignored). All numbers were computed by script, not typed by hand.
- **Drafted:** 16 of 17 records, all still `draft`.
- **Not drafted: TCP/IP Q1(c)** (link error). The notes never mention cable types and the greyscale scan can't show line styles. Recommended status: `insufficient_evidence`.
- **Validation:** converter `--check` on all three copies gives 0 errors; 1 warning, the empty TCP/IP Q1(c).
- **Found while drafting** (recorded in the draft notes for owner review):
  - **Conflicts in the notes.**
    - `oosad_notes_03`: slide 53 has an arithmetic slip (−39,357 vs −30,357), and slide 54 gives 1.76 years where the spreadsheet on slide 55 gives 1.8 years.
    - `os_notes_02`: slide 37 ends a sequence with "Ready → Exit", but the diagram only allows Exit from Running.
  - **Missing labels.** The OS "simple batch" question *is* covered by `os_notes_01` p20–21, and OS Q1C-I by p22–24. Neither is in RELEVANT LOCATIONS yet. Changing labels is the owner's decision.
  - **Ingestion gap.** 71 PPTX picture placeholders are not flagged as figures (see ingestion-design §7). Fix planned as pptx-0.4.
- **Owner's next action:**
  1. Review the three `.draft.docx` copies in Word, correct them, add diagram images, and set status, reviewer and date.
  2. Replace the originals.
  3. Re-run the converter and build `eval-all-v0.3`.

## 2026-12-07 — Answer models pulled; VRAM and speed spike

- **Pulled** `qwen3:8b` and `qwen3:4b` (both Q4_K_M).
- **Spike** `scripts/benchmarks/ollama_fit.py`:
  - 8B warm: 46 tok/s, 100% GPU, but it does not fit next to the embedder (Ollama evicts it).
  - 4B: fits with the embedder, 80 tok/s, but leaks its reasoning text despite `think: false`.
  - Details are in ADR-0004.
- **Next (Phase 4):** choose how to handle the 8B and embedder memory conflict (query embedding on CPU vs model swapping vs 4B), then implement grounded generation.

## 2026-12-07 — Step B reviewed; `eval-all-v0.3` built

- **Key-point numbering fix:** see the fix log. Committed as `a622c2f`.
- **Owner review:**
  - The owner reviewed all 17 draft records in Word. 16 are now `verified` (reviewer kow, 2026-12-07) and TCP/IP Q1(c) is `insufficient_evidence`.
  - Answer diagrams for OS Q1A and Q1C-III were drawn in draw.io. The sources are in `data/assets/editable_sources/`, named `<asset_id>.drawio`.
  - Relevant locations of 5 records were revised (see retrieval-design.md §5a).
- **Notes correction:**
  - A find-and-replace of "draft" → "verified" had turned the reviewer notes into "Verified by Claude … needs owner review".
  - With the owner's approval, Claude rewrote the notes only, to "Drafted by Claude …; reviewed and accepted by kow". Open questions the owner had already settled were reworded as decisions.
  - Verified that only the notes field changed.
- **Dataset:**
  - Backed up the originals, then replaced them with the reviewed copies. Backups are in `data/evaluation/authoring/backups/`.
  - Conversion: 0 errors, 0 warnings.
  - Built `eval-all-v0.3`: 17 records, all `development`.
- **Retrieval re-run on v0.3:** dense MRR 0.573, Hit@5 0.706, Recall@20 0.703. Dense remains the best. The rise from v0.2 comes from the label changes, not from a system change.
- **Next:** Phase 4 generation (pending the 8B/embedder memory decision) and Step A labels for the validation papers.

## 2026-12-07 — Phase 4 runtime: qwen3:8b on GPU, query embeddings on CPU

- **Owner decision:** keep `qwen3:8b` on the GPU and embed queries on the CPU.
- **Code:**
  - `OllamaEmbedder(options=...)` passes Ollama runtime options.
  - The retriever's `embedder.query_options` applies to queries only, so chunks are still embedded on the default device.
  - 2 tests added; both failed before the change.
- **Config:**
  - `configs/retrieval.json` is now `retrieval-0.4-dense-cpuq`.
  - The former default moved to `configs/experiments/retrieval-0.2-dense.json`.
- **Measured:**
  - Both models stay resident (8B 100% GPU, embedder on CPU at about 2.2 GB RAM).
  - Query p50 is 272 ms on CPU vs 135 ms on GPU.
  - Metrics on `eval-all-v0.3` are identical except nDCG@10 (0.460 vs 0.467, one record). Details in ADR-0004, which is now Accepted.
- **Next:** grounded generation (context assembly, prompt, citations, insufficient evidence) and the generation evaluation.

## 2026-12-07 — Phase 4: grounded generation pipeline and first evaluation

- **Built:**
  - `domain/answer.py`.
  - `generation/`: context assembly, versioned prompts, citation parsing, abstention and coverage detection, and the Ollama chat client with streaming and TTFT.
  - `application/answering.py`.
  - `evaluation/generation_eval.py` with a report and a blank human rubric CSV.
  - Scripts `scripts/ask.py` and `scripts/eval_generation.py`.
  - `latest_dataset` moved to `evaluation/dataset_builder.py`.
- **Tests:** 22 new; 129 pass in total. Fixed and regression-tested: a null `reference_answer` crashed the report (TCP/IP Q1C).
- **Experiments on `eval-all-v0.3` development** (qwen3:8b), details in generation-design.md §3:
  - `gen-0.1`: 10 of 16 false abstentions, correct abstention 1/1.
  - `gen-0.2`: 16 of 16 false abstentions.
  - `gen-0.3`: 0 false abstentions, but missed the required abstention and fabricated answers.
  - `gen-0.4-think`: better reasoning, p50 24 s, 2 empty truncated answers, still fabricates.
  - Context recall is 0.47 in every run.
- **Conclusion:** none of the four is acceptable yet. The bottlenecks are retrieval context recall and exam figures that are not available as text. `gen-0.1` stays the default (safest failure mode).
- **Next:**
  - Owner decisions: figure text for figure-dependent questions; whether the thinking latency is acceptable.
  - Context-recall work: pptx-0.4 picture-placeholder figures, more or adjacent context.
  - Human rubric scoring.

## 2026-12-07 — Diagrams step 1: picture placeholders and figure OCR (pptx-0.4)

- **Owner approved** the "now" items for diagrams: OCR plus picture placeholders, and a figure-text section in the evaluation template. A vision-model spike comes later and needs its own approval.
- **Code:**
  - `document_processing/image_ocr.py`: RapidOCR on the torch backend, CPU. No new dependency; the bundled models are already installed.
  - The PPTX extractor now records picture placeholders and OCR'd figure text.
  - The pipeline builds the OCR engine from `pptx.ocr`.
  - 7 tests added; 136 pass in total.
- **Re-ingested** the 28 PPTX decks (about 9 min); corpus `a24541bf84af`. 524 of 558 figures now have OCR text.
- **Retrieval (dense):** Recall@20 0.70 → 0.76 and Recall@10 0.51 → 0.55, but MRR 0.57 → 0.53 (mixed).
- **Generation (`gen-0.1`):** false abstentions 10 → 7; cited-relevant precision 0.58 → 0.84; the correct abstention is kept.
- **Found:** OS Q1B parts are chained (each continues from the previous state), so the model needs the earlier parts.
- **Environment:** Ollama was not running after a restart; Claude started `ollama serve`.

## 2026-12-07 — Figure text for figure-dependent questions

- **New optional section** QUESTION FIGURE TEXT in the template:
  - the converter reads it into `question.figure_text`;
  - it warns when question images exist without it;
  - `build_query` adds `Figure (as described): …`.
- **Tests:** 3 added; 139 pass in total. The template round-trip test caught an instruction line starting with "QUESTION " that was read as a heading; reworded.
- **Owner's three authoring DOCX files:** empty QUESTION FIGURE TEXT sections inserted (17), after a backup to `authoring/backups/`. Converted records are identical.
- **Records that need it:** 9 have question images: OOSAD Q1C-I/II, OS Q1C-I/II/III, TCP/IP Q1A-I/II, Q1B and Q1C.
- **Next:**
  - The owner types the figure text.
  - Rebuild the dataset as `eval-all-v0.4` and re-run retrieval and generation.

## 2026-12-07 — Figure text filled; earlier parts shown to the answer model

- **Figure text:** at the owner's request, Claude transcribed the 3 distinct question figures into the 9 QUESTION FIGURE TEXT sections:
  - OOSAD formulas 1 and 2;
  - OS Figure 1.1 CPU/I-O timeline;
  - TCP/IP Figure 1 topology, noting that all links look solid in the greyscale copy.
  - Each record's notes say the text was transcribed by Claude and needs an owner check.
  - Backups were made first. Conversion: 0 errors and 0 warnings. Built `eval-all-v0.4`.
- **Earlier parts (owner decision: include them):**
  - `previous_parts()` groups parts by paper, parent and shared parent context, and uses only question text (no answers).
  - Measured with them in the search query (`retrieval-0.5`, now an experiment): worse and slower.
  - Default `gen-0.6` shows earlier parts to the model only, through a separate search query in `QuestionAnswerer.answer(retrieval_query=...)`.
  - Search default is back to `retrieval-0.4-dense-cpuq`. Older generation experiments are pinned to the retrieval-0.4 config for reproducibility.
- **Tests:** 142 pass.
- **Results:** generation-design.md §3b. False abstentions 7 → 3 (figure text) → 2 (`gen-0.6`). By Claude's reading, about 4 of 16 answers are correct; the remaining errors are mostly reasoning.
- **Next (owner):**
  - check the figure text;
  - decide on thinking mode (better reasoning, about 25 s per answer);
  - score the rubric.

## 2026-12-07 — Accuracy experiments: thinking, oracle context, expansion, reranker

- **Committed:** `556f579`, generation experiments `gen-0.7` to `gen-0.13`.
- **Findings** (generation-design.md §3c; verdicts are Claude's reading, not a rubric score):
  - `gen-0.8-think` is the most accurate configuration so far: about 6 of 16 correct plus 3 almost right, against 3 for `gen-0.6`. Its p50 is 35 s.
  - The oracle-context diagnostic (`--oracle-context`) shows that reasoning is the first bottleneck and retrieval the second.
  - More context, query expansion (`expand-0.1`) and prompts `answer-0.4`/`answer-0.5` gave no gain.
  - Thinking mode never abstains on TCP/IP Q1C.
- **Reranker:**
  - Added `retrieval/reranker.py`: Qwen3-Reranker-0.6B, transformers + torch, pinned revision, optional RRF fusion. Also a `rerank` extra in `pyproject.toml`.
  - Retrieval-only results (retrieval-design.md §5c): MRR 0.531 → 0.489 (rerank) and 0.417 (rerank + RRF). OS and TCP/IP regress, so it is **not adopted**.
- **Tests:** 150 pass.
- **Owner question on textbooks:** not added. Textbooks stay excluded under CLAUDE.md §2.3. The oracle runs show the notes contain the answers, and the failures are reasoning and ranking. Any later supplementary tier needs an ADR first.
- **Next (owner decisions):**
  - more should-refuse records;
  - whether to adopt thinking mode;
  - latency work, such as Ollama KV-cache and flash-attention settings so 12 chunks fit on the GPU, or thinking only for calculation and scenario questions.

## 2026-12-08 — Accuracy strategy step 1: draft Q2–Q5 of the three development papers

- **Plan:** `docs/design/accuracy-strategy.md` (S1.1, grow the evaluation set).
- **Tooling:**
  - `fill_docx_drafts` can now add question blocks that are missing from the authoring file (`docx_template.add_question_block`).
  - It fills a draft's question part (metadata, parent context, question text, figure text, relevant locations) only where the field is empty.
  - Still writes to a copy under `drafts/`; the original is unchanged. 2 new tests; 152 pass; Ruff clean.
- **Drafts** (private, under `data/evaluation/authoring/drafts/`; all `draft`, not reviewed):

  | Paper | Records in copy | Converter check |
  |---|---|---|
  | UCCD2103_MAY2024 (OS) | 33 (24 new) | 0 errors, 1 warning (Q3C-I / Q3C-III near-duplicate) |
  | UCCD2003_MAY2025 (OOSAD) | 27 (23 new) | 0 errors, 0 warnings |
  | UCCN2243_MAY2025 (TCP/IP) | 26 (22 new) | 0 errors, 1 warning (Q2A-I / Q2A-II near-duplicate, shared parent context) |

- **Method:** Claude transcribed the questions from the paper images and drafted the answers from the cited lecture slides only. Calculations were checked in Python. Each record's notes list what is uncertain: diagrams to draw, ambiguous wording, evidence gaps (for example the IPv4 default-route syntax and SSH encryption are not on any slide found).
- **Next:** owner review of the three draft copies. Then replace the originals (with backups), rebuild the dataset as `eval-all-v0.5`, and re-baseline.

## 2026-12-08 — Step 1 reviewed: `eval-all-v0.5` (86 records)

- **Review:** the owner (kow) reviewed all Q2–Q5 drafts of the three development papers and accepted them as drafted. The owner had also marked the 24 OS records verified in Word.
- **Diagrams:** at the owner's request, Claude drew the 10 diagram answers in draw.io from the accepted text answers: OOSAD Q2(c), Q3(a), Q4(a), Q5(c), Q5(d); TCP/IP Q4(a)(i), Q4(a)(ii); OS Q3(a), Q5(a)(i), Q5(a)(ii).
  - `.drawio` sources in `data/assets/editable_sources/`; PNGs exported with the draw.io desktop CLI. The record notes say the diagrams were drawn after the review.
  - `fill_docx_drafts` gained `answer_images` (picture + caption into an empty ANSWER ASSETS section). 1 new test; 153 pass; Ruff clean.
- **Verification:** `data/evaluation/authoring/drafts/review_2026-12-08.py` records the review in the notes and sets the 69 new records to `verified` (reviewer kow, 2026-12-08) on the owner's instruction. Q1 records untouched.
- **Data:** the three draft copies and the originals were backed up (`authoring/backups/*.20261208-0044*.docx`, `*.20261208-004522.docx`). The reviewed copies replaced the originals.
  - Conversion: 0 errors; 2 near-duplicate warnings, both within a paper and therefore within one split.
  - Built `eval-all-v0.5`: 86 records (oosad 27, operating_systems 33, tcpip 26), all development; 85 verified, 1 insufficient_evidence; +69, no changes or removals.
  - The ZIP backup (`scripts/backup_data.py`) was not run because no `BACKUP_DIR` is set.
- **Next:** S1.3 numeric checker and judge calibration; re-baseline `gen-0.6` and `gen-0.8-think` on `eval-all-v0.5`.

## 2026-12-08 — Baselines on `eval-all-v0.5` (86 records, development split)

- **Retrieval (`retrieval-0.4` dense, CPU queries):** hit@5 0.80, recall@5 0.61, recall@10 0.72, recall@20 0.83, MRR 0.643, nDCG@10 0.606.
- **Generation runs:**
  - `gen-0.6` (fast, the default): p50 3.1 s. 98.7% of answers cite; cited-relevant precision 0.688; context recall 0.694; 1 answer cut off.
  - `gen-0.8-think`: p50 32.9 s, max 151 s. 83% of answers cite; precision 0.634. 14 answers were cut off at `num_predict` 6000, mostly with no text at all.
- **Answer accuracy:** Claude's reading of each answer against the key points and reference answer. This is not a calibrated rubric (S1.3 is still to do).
  - Key: C correct, P partial, W wrong, X wrongly abstained, T cut off.
  - The Score column is (C + P/2) / n.

  | Group | n | fast C/P/W/X/T | fast score | think C/P/W/X/T | think score |
  |---|---|---|---|---|---|
  | **All** | 86 | 37/14/24/11/0 | 51% | 47/12/11/2/14 | 62% |
  | OOSAD | 27 | 19/6/2/0/0 | 81% | 22/4/0/0/1 | 89% |
  | Operating Systems | 33 | 9/4/13/7/0 | 33% | 13/4/6/2/8 | 45% |
  | TCP/IP | 26 | 9/4/9/4/0 | 42% | 12/4/5/0/5 | 54% |
  | calculation | 18 | 1/3/11/3/0 | 14% | 8/2/2/0/6 | 50% |
  | diagram | 12 | 1/4/3/4/0 | 25% | 3/5/0/1/3 | 46% |
  | other (configs, pseudocode) | 7 | 1/1/2/3/0 | 21% | 2/2/2/0/1 | 43% |
  | explanation | 19 | 12/4/3/0/0 | 74% | 12/3/2/0/2 | 71% |
  | short answer | 19 | 13/1/4/1/0 | 71% | 13/0/4/1/1 | 68% |
  | comparison | 11 | 9/1/1/0/0 | 86% | 9/0/1/0/1 | 82% |

- **Findings:**
  - Recall-type questions (explanation, short answer, comparison) are about 70–85% with either mode. Thinking adds nothing there and costs about 10 times the time.
  - Worked problems are where answers fail. With fast mode, calculation is 1/18 correct; with thinking it is 8/18. Fast mode's typical errors are wrong arithmetic, wrong constants (nice-to-weight values, segment bases) and abstaining on figure-based questions.
  - Of the 14 cut-off thinking answers, 11 are calculation, diagram or other questions. These are exactly where thinking helps, so the token budget hurts the questions that need it most.
  - Thinking still gets these wrong:
    - OS: the 7-state chained transitions (Q1B-III to Q1B-V), the semaphore deadlock question (Q5C, whose correct answer is no deadlock), the index-block portions (Q3C-I) and the two-level page table (Q4B).
    - TCP/IP: EUI-64 (Q3A-I), the /106 IPv6 subnet (Q3A-II) and NAT on the wrong router (Q2A-I).
  - Expected abstention: TCP/IP Q1C was abstained on by fast mode (correct); thinking mode answered a different question.
- **Next (accuracy-strategy.md):** route by question type (S4). Recall-type questions go to fast mode; worked problems go to thinking with a larger output budget, or to a calculation aid (S2). Then S1.3 judge calibration against these readings.

## 2026-12-08 — Accuracy strategy S4: routing by question type (`route-0.1`)

- **Built:**
  - `generation/routing.py` (`QuestionRouter`) with five deterministic regex rules (calculate, value, draw, configure, apply). They are matched against the question without its earlier parts.
  - `application/answering.py`: `RoutedAnswerer` and `build_routed_answerer`, which share one retriever between the routes.
  - `GeneratedAnswer.route` and `route_rule`.
  - The generation eval reports the route for each record, plus count, latency and cut-offs per route. `ask.py` and `eval_generation.py` accept a routing config.
  - `configs/experiments/route-0.1.json`: fast route `gen-0.6`, worked route `gen-0.8-think`.
- **Tests:** 23 new (`tests/unit/test_routing.py`); 176 pass; Ruff clean.
- **Results on `eval-all-v0.5`** (Claude's reading; details in generation-design.md §3d):
  - 48 questions fast, 38 worked. p50 5.8 s (fast 2.3 s, worked 71 s); 9 cut off.
  - Score 57% (C 40 / P 18 / W 16 / X 3 / T 9). The prediction from recombining the earlier runs was 63%; `gen-0.8-think` scored 62% and `gen-0.6` 51%.
- **Finding:** 44 of 86 answers changed between runs with identical settings (temperature 0, seed 1), mostly on the thinking route. Single runs cannot separate configurations about 5 points apart.
- **Decision:** routing stays an experiment; the default config is unchanged. The owner asked to stop after `route-0.1`. `route-0.2` (larger output budget, `gen-0.15-think-long`) is prepared locally and not run.
- **Next:**
  1. Make runs repeatable, or repeat each config about 3 times and report the mean and range.
  2. Then `route-0.2`.
  3. S2 calculation aid.

## 2026-12-09 — Repeatable runs, q8 KV cache, calculator tool, scoring tool

- **Owner review:** the owner checked the 10 draw.io answer images.
- **Built** (details in generation-design.md §3e):
  - Found the cause of the run-to-run variation (Ollama prompt-cache reuse) and added `--cold` mode to `scripts/eval_generation.py`. Repeated cold runs give identical answers. Fix-log entry added.
  - Owner-approved server settings `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, set for the server process only: `num_ctx` 16384 now fits fully on the GPU (37/37 layers, 6.3 GB, 44.8 tok/s against 13.6 tok/s).
  - `configs/experiments/gen-0.15-think-long.json` and `route-0.2.json` (larger output budget).
  - Calculator tool (calculation-aid-design.md option A, owner-approved, including the bounded tool loop): `generation/calculator.py`, the tool loop in `OllamaChat`, prompt `answer-0.6`, configs `gen-0.16-calc`, `gen-0.17-think-calc`, `route-0.3`, `route-0.4`.
  - Scoring tool `scripts/score_generation_run.py` with `evaluation/answer_scores.py` (carries scores of identical answers over) and `evaluation/numeric_check.py` (hint only; 24/30 agreement with manual readings).
- **Tests:** 55 new (cold model 4, answer scores 7, numeric check 6, calculator 31, tool loop 7); 231 pass; Ruff clean.
- **Result:** cold `route-0.1` (normal cache), Claude's reading: 59% (C 42 / P 17 / W 15 / X 5 / T 7); fast route 76%, worked route 37%; p50 8.3 s including 3.7 s model load.
- **Result `route-0.4`** (fast + calculator on the worked route, q8 cache): 51%; fast route 75% (q8 cache barely changes the score), worked route 21% against 37% with thinking. The tool was used in only 4 of 38 worked answers. Not adopted.
- **Result `route-0.3`** (thinking + calculator, q8 cache): 55%; worked route 30% against 37%, with 12 cut off against 7; the tool was called twice. Not adopted.
- **Conclusion:** the calculator tool is kept in the code but not used in any config. The model does not choose to call it.
- **Next session:** (1) the `route-0.1` repeat with the q8 cache, a clean baseline for these settings; (2) `route-0.2` (larger output budget); (3) S3 retrieval enrichment.
- **Schedule:** the owner stops at 04:00, so the runs were reordered to `route-0.4`, then `route-0.3`, with a 03:50 cutoff. `route-0.2` and the `route-0.1` repeat with the q8 cache move to the next session.

## 2026-12-09 (evening) — New baseline after the Ollama update

- Ollama had updated itself from 0.30.11 to 0.40.21 (same qwen3:8b digest). Restarted it with the owner-approved q8 cache and flash attention, and ran the pending `route-0.1` repeat cold.
- **Result** (Claude's reading): 56%, fast route 76%, worked route 32%, 9 cut off, worked p50 82 s. This is the baseline for 0.40.21 + q8.
- **Findings:** the update rewords answers (18/48 fast answers identical) but leaves the fast-route score unchanged. Runtime changes move the worked route by about ±4 points, so `route-0.3`'s lower score was mostly the settings; the calculator decision (not adopted) stands. Design doc §3e updated.
- **Result `route-0.2`** (worked route with `num_ctx` 16384 and `num_predict` 11000): 59% against 56%; worked route 38% against 32%; calculation 44% against 33%; cut off 5 against 9. Only the 4 previously cut-off answers changed (2 C, 1 P, 1 W); everything else was identical. Worked p50 unchanged at 82 s; max 294 s.
- **Decision (owner):** `route-0.2` is the working config and the baseline for further experiments (Ollama 0.40.21, q8 cache, cold). The default `configs/generation.json` is unchanged.
- **Next:** S3 retrieval enrichment; the validation split (S1.2) before adopting any routing config as the default.

## 2026-12-10 — S3 contextual enrichment: built and measured on retrieval

- **Built:** `retrieval/enrichment.py` (context sentences from deck title, neighbouring slide titles and slide text; reviewable JSONL store keyed by chunk text hash; resumable), the `enrichment` block for dense retrievers (search-only text; refuses partial enrichment), `scripts/enrich_chunks.py`, and configs `retrieval-0.8-dense-ctx`, `retrieval-0.9-dense-ctx-rrf`, `gen-0.18-ctx`, `gen-0.19-think-long-ctx`, `route-0.5`.
- **Run:** qwen3:8b fast mode wrote sentences for all 2,187 chunks in 44 min (median 40 words, none cut off). Spot check of 25 by Claude: faithful, no invented facts.
- **Retrieval** (86 records): enriched MRR 0.637, recall@10 0.755; fused MRR 0.674, recall@10 0.745; plain 0.640 / 0.724. OOSAD and TCP/IP gain, Operating Systems loses (MRR 0.728 → 0.679 fused). Not adopted yet; details in retrieval-design.md §5d.
- **Fixed:** the embedding cache dropped vectors of other text sets (fix log).
- **Tests:** 8 new (7 enrichment, 1 cache regression); 240 pass; Ruff clean.
- **Next:** generation test `route-0.5` against `route-0.2` (about 1.5 h).
- **Result `route-0.5`** (`route-0.2` with the enriched RRF retrieval `retrieval-0.9`; Claude's reading): 56% against 59%. OOSAD 87% against 83%, Operating Systems 35% against 42%, TCP/IP 52% against 56%. Fast route 75% against 76%, worked route 33% against 38%, 9 cut off against 5, worked p50 92 s against 77 s. 6 answers better, 10 worse.
- **Decision:** enrichment not adopted; `route-0.2` stays the working config. Code, configs and the sentence file are kept. Details in retrieval-design.md §5d.
- **Next:** label validation-split records (S1.2) so that further small gains can be confirmed; a less repetitive enrichment prompt (`ctx-0.2`) only after that.

## 2026-12-10 — Validation drafts (S1.2) and Phase 5 student app

- **Plan (owner-approved):** first label the validation split and confirm `route-0.2` against `gen-0.6` once, with a decision rule fixed in advance; build the Streamlit app while the owner reviews.
- **Validation drafts** (private, `data/evaluation/authoring/drafts/`): UCCD2003_DECEMBER2025 (22 records), UCCD2103_MAY2025 (38), UCCN2243_OCTOBER2025 (25).
  - Questions transcribed from the scans; relevant locations, reference answers and key points drafted by Claude from the cited slides. All are `draft`.
  - Each passes `convert_docx_to_jsonl.py --check` with 0 errors.
  - 14 cross-split near-duplicate warnings against development records need an owner decision before v0.6 is built.
  - **Waiting for owner review.**
- **Student app (Phase 5):**
  - `ui/presenter.py` (pure display rules: cited and uncited sources, insufficient evidence, warnings for missing, invalid and cut-off citations, plain error text) and `ui/streamlit_app.py` (subject, question, marks; one expander per source; answerer cached with `st.cache_resource`).
  - Optional `ui` extra: `streamlit==1.65.0`. Run instructions in setup-and-deployment.md §4.
- **Tests:** 12 new (9 presenter, 3 AppTest smoke tests with a fake answerer, skipped without streamlit); 252 pass; Ruff clean.
- **Manual end-to-end** (real app file through AppTest, real corpus, Ollama 0.40.21):
  - PCB question, `gen-0.6`: answered in 18 s, cited os_notes_02 slides 6–7.
  - Off-syllabus question: "INSUFFICIENT EVIDENCE" notice shown.
  - SSTF question, `route-0.2`, worded "give": went to the fast route and answered wrong. It copied the slide's 55.3 instead of computing.
  - The same question worded "calculate": took the worked route, gave the correct 248 / 27.56, but took 371 s. The running Ollama probably lacks the q8 cache and flash attention settings.
  - The "Ollama down" path is covered by the smoke test only; the running server was not stopped.
- **Next:** owner review of the validation drafts and the near-duplicate decision, then eval-all-v0.6 and the confirmation run.
- **Near-duplicate decision (owner, 2026-12-10):**
  - The 3 exact repeats are excluded: OS MAY2025 Q2A-III and Q5C-I, TCP/IP OCT2025 Q4A-III.
  - The 11 new-number variants stay in validation as a documented exception.
  - **Implemented:**
    - `exclusions` ({record_id: reason}) in `configs/evaluation_dataset.json`, config version 1.1.
    - The dataset builder drops excluded records and their assets. It rejects exclusions that name an unknown record or give no reason, and lists exclusions in the manifest and the CHANGELOG.
    - Rule written into dataset-governance.md §4.
  - 2 new tests; 254 pass.
  - Validation will have 82 records once the drafts are reviewed.
- **Backup:** `ai-answerme-data-20261210-035401.zip` (64.1 MiB) to OneDrive, including the validation drafts.
- **Validation review (owner):** kow reviewed all 85 drafted records of the three validation papers and accepted them as drafted; the draft copies were not edited.
  - On the owner's instruction, `data/evaluation/authoring/drafts/review_2026-12-10.py` did the same steps as on 2026-12-08:
    - recorded the review in the notes, replacing each owner-action request with its outcome;
    - noted the exclusion in the notes of the 3 exact repeats;
    - set all 85 records to `verified` (reviewer kow, 2026-12-10).
  - No answer diagrams were drawn for the validation papers.
  - Backups: `authoring/backups/*.20261210-133810.docx`. The verified copies replaced the originals.
- **Built `eval-all-v0.6`:**
  - 168 records: development 86 (unchanged), validation 82.
  - By subject: oosad 49, operating_systems 69, tcpip 50.
  - 167 verified, 1 insufficient_evidence; 3 excluded, listed in the manifest and CHANGELOG.
  - Conversion: 0 errors; the 14 near-duplicate warnings are the documented exceptions or exclusions.
- **Next:** the confirmation run on `--split validation` with the decision rule fixed in advance: `gen-0.6` against `route-0.2`, cold, Ollama 0.40.21 with the q8 cache and flash attention. Also `retrieval-0.4`.
- **Confirmation run** (validation, 82 records, cold; Ollama 0.40.21 own server with flash attention and q8 cache; Claude's reading):
  - `gen-0.6` 40%; `route-0.2` **56%**.
  - Fast-route answers identical to `gen-0.6`. Worked route: 18 answers better, 0 worse.
  - Worked p50 73 s, max 286 s; 5 cut off.
  - `retrieval-0.4` on validation: MRR 0.630, recall@10 0.660.
  - The fixed decision rule is met. Details in generation-design.md §3f.
  - **Waiting for the owner's approval** to make `route-0.2` the default and to set the Ollama settings permanently.
- **Adopted (owner, 2026-12-10):** the routing config is now the default.
  - `configs/generation.json` is `route-1.0` (same settings as `route-0.2`).
  - The fast route moved unchanged to `configs/generation-fast.json` (`gen-0.6`).
  - `route-0.1` to `route-0.4` now point their fast route at that file, so they still reproduce.
  - The Ollama settings `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` are set as Windows user environment variables; see setup-and-deployment.md §4.
- **Fixed (app):** with Ollama stopped, the app failed while starting, because the search index embeds through Ollama. It showed a raw `EmbeddingError` with the URL.
  - Startup failures now go through `run_app` and `describe_error`, which treats `EmbeddingError` like `GenerationError`, so the page shows a plain "start Ollama, then reload" message.
  - 2 regression tests; 256 pass.
  - Checked on the real app with Ollama stopped.
- **Score calibration (owner's choice of next step):**
  - Built `evaluation/calibration.py` (stratified seeded sample, agreement, kappa, confusion) and `scripts/calibration_sheet.py` (`make` writes a blind Word sheet; `compare` reads the owner's codes). 5 new tests.
  - Sheet `reports/calibration/val-2026-12-10/`: 24 validation answers (8 C, 6 P, 6 W, 4 X by Claude's codes, hidden), seed 20261210, from the `gen-0.6` and `route-0.2` runs.
  - The `compare` step was checked on a throwaway copy, since deleted.
  - **Waiting for the owner's scores.**
- **Calibration result (`val-2026-12-10`):** the owner scored 24 answers blind.
  - Agreement 79% (19/24), kappa 0.71, just below the 80% target.
  - All 5 disagreements are Claude being one step stricter. The `route-0.2` adoption is unaffected.
  - **Adopted (owner):** two scoring rules for future scoring: P, not W, when the method or a key point is right; C, not P, for thin elaboration or a minor omission.
  - Past scores are unchanged. Re-check after the next scored runs. Details in evaluation-framework.md §4a.

## 2026-12-10 — Phase 6 hardening (first pass)

- **Clean clone:** the full suite (261 tests) passes in a fresh clone with no `data/` content, so CI needs no private material.
- **Threat-model gaps closed (test first):**
  - T3: ZIP containers with absolute, drive-qualified or `..` entry names are now rejected. All 41 real lecture-note files still pass validation.
  - New regression tests in `tests/unit/test_hardening.py` for T2 (high-ratio member), T5 (injected document text stays inside the excerpts, for every prompt version) and T11 (every generation config bounds output and context; default routes resolve; finite client timeouts).
- **Dependency audit:** `pip-audit` (added to the `dev` extra) reports 89 known vulnerabilities in pillow, filelock and soupsieve (indirect). All fixes need Python ≥ 3.11. This is recorded as an open owner decision (threat-model.md §5); the interim risk is low.
- **CI:** `.github/workflows/ci.yml` runs Ruff lint and format, pytest, and pip-audit (report-only), on Python 3.10 and 3.12, with CPU PyTorch.
- **Docs:** threat model (status, tests per threat, §5 known gaps), development workflow (CI), setup table.

## 2026-12-10 — Python 3.12 upgrade; dependency audit cleared (owner decision)

- **Environment:** Python 3.12.10 installed (user scope). New `.venv` on 3.12 with CUDA PyTorch 2.14.1+cu130. The 3.10 venv is kept as `.venv-py310`, ignored by Git and Ruff.
- **Audit fixes:**
  - `streamlit` 1.65.0 → 1.68.0, because 1.65.0 capped pillow below 13. This is the only direct dependency change.
  - Security floors `pillow>=13.0` and `filelock>=4.3`; build `setuptools>=84.1`.
  - `pip-audit`: **no known vulnerabilities** (was 89). The CUDA torch builds are not on PyPI; their version numbers were audited separately: none.
- **Code:** `requires-python >=3.12`, Ruff target `py312`. Two `timezone.utc` → `datetime.UTC` fixes from Ruff UP017.
- **CI:**
  - Python 3.12 only; the audit is now blocking, plus a torch version-number audit.
  - CPU torch pinned to 2.14.1; installs with `-c constraints.txt`.
  - Actions moved to checkout@v5 and setup-python@v6 (Node 24).
- **Finding: parser drift.** A fresh install pulled `docling` 2.157.0 and `rapidocr` 3.10.1. Re-parsing the 41 lecture-note files with them changed all 41 against the stored corpus:
  - OCR text on 30 slides;
  - figure positions on every TCP/IP file;
  - tcpip_notes_07 went from 311 to 295 elements.

  The new environment therefore uses the old environment's exact versions, except the security fixes and streamlit. These are saved in the new `constraints.txt` and used by setup and CI. A parser upgrade is a separate change: it needs a re-ingest, new baselines and owner approval (setup-and-deployment.md).
- **Verification on 3.12:**
  - Ruff clean; 277 tests pass.
  - Re-parse of the 41 files with the pinned parsers, into a scratch folder: 39 identical. 2 (tcpip_notes_05, tcpip_notes_10) differ only in 7 figure/table boxes by under 0.03 pt, with text identical. Probably GPU rounding; retrieval does not use boxes.
  - Validation retrieval (`retrieval-0.4`) matches the earlier report line for line (MRR 0.630, nDCG@10 0.565).
  - One real question through `scripts/ask.py`: fast route, 9.7 s, 45 tokens/s, 5 valid citations.
  - The Streamlit 1.68 app starts and reports healthy.
- **Finding: Ollama settings affect retrieval.** An `ollama serve` started from a shell opened before the user environment variables existed ran without flash attention. Validation MRR dropped to 0.606 (12 records moved a rank or two) in both the 3.10 and 3.12 environments. Restarting with the settings restored 0.630. Noted in setup-and-deployment.md §4.
- **Open issue (fixed the same day, see the housekeeping entry below):** `corpus_manifest.json` listed only the files of the last ingestion run. The stored one came from a two-subject run: 28 files, label `a24541bf84af`, while all 41 documents are present and used. Retrieval reports carry that label. A fix (a manifest over all stored documents) would change the label and needs a decision.

## 2026-12-10 — S5 abstention check (owner's choice of next step)

- **Abstention probes:** 50 questions the notes do not answer (dataset-governance.md §7, schema `abstention-probe/0.1`).
  - Drafted by Claude and checked by term search over all 41 lecture-note files; 7 drafts whose topic the notes explain were dropped.
  - **Owner verified all 50** (kow, 2026-12-10). Development 29, validation 15, test 6.
  - New code: `domain/evaluation.py` (`AbstentionProbe`), `evaluation/abstention.py`, `scripts/eval_abstention.py`.
- **Baseline (`route-1.0`):** missed abstentions 5 / 29 on development and 5 / 15 on validation.
- **Check:** `generation/abstention_check.py`, wired through `abstention_check` in a generation or routing config.
  - `scripts/estimate_abstention_check.py` estimates a check from stored scored runs, without regenerating answers.
  - `check-0.1` with code verification of the quote and topic was far too strict: development 59% → 42%.
  - `check-0.2`, refusing only on the model's NONE, met the exit rule.
  - Details: generation-design.md §3g.
- **Validation (`route-1.1-check`):**
  - Probes: 13 / 15 refused end to end (baseline 10).
  - Exam: 0 of 82 refused by the check, so the score stays 55.5% (Claude's reading; estimate from the stored cold run).
  - Adds about 1.5 s per question.
- **Detector fix:** a marker line with no citation above it now counts as abstaining, which fixes a missed refusal on a probe. The existing test for partial answers still holds.
- **Tests:** 298 pass (new: `test_abstention.py`, `test_abstention_check.py`).
- **Adopted (owner, 2026-12-10):** `configs/generation.json` is now `route-1.1` (`route-1.0` + `check-0.2`).

## 2026-12-10 — Housekeeping (owner's choice)

- **Backup now includes `reports/`** (`storage/backup.py` `DEFAULT_INCLUDE`; 16 MB). It holds the scored runs, which the abstention estimates depend on, and the owner's calibration scores, which cannot be regenerated. Test: `test_backup_includes_scored_reports`.
- **Corpus manifest covers the whole corpus.**
  - A subject-limited ingestion run now keeps the stored documents of the other subjects in `corpus_manifest.json` (`IngestionPipeline._stored_outcomes`). Its corpus label equals a full run's. Test: `test_subject_limited_run_keeps_other_subjects_in_the_manifest`.
  - Rebuilt with a full cached run (`reports/ingestion/20261210-180350.md`); no file was re-parsed, and all 41 documents are byte-identical (SHA-256 before and after).
  - **Corpus label mapping:** `a24541bf84af` (old two-subject manifest, 28 files listed) and `b34c34a1e4e3` (all 41 files) are the **same documents**. Every report before 2026-12-10 18:03 that shows `a24541bf84af` used all 41 documents. The old manifest is kept as `data/processed/corpus_manifest.a24541bf84af.json.bak`.


## 2026-12-10 — Final held-out test run (owner's request)

- **Protocol fixed first:** evaluation-framework.md §4b, before any test answer was generated. Config frozen: `route-1.1`, `retrieval-0.4`, corpus `b34c34a1e4e3`, commit `0e3129f`.
- **Test data:**
  - 3 test papers (UCCD2003_MAY2026, UCCD2103_DECEMBER2025, UCCN2243_MAY2026) transcribed, labelled and drafted by Claude.
  - **Owner reviewed and accepted all drafts**; verified by kow.
  - 4 exact repeats of development or validation questions excluded (owner decision; dataset-governance.md §4; `configs/evaluation_dataset.json` 1.2).
  - Dataset `eval-all-v0.7`: test 78 records (77 verified, 1 insufficient_evidence).
- **Runs**, once each, cold, with no failures or reruns: retrieval, then generation, then the 6 test probes.
- **Results (Claude's reading; pilot-sized, indicative only):**
  - Test **55.1%**: development 59.3%, validation 55.5%.
  - By subject: OOSAD 75%, OS 48%, TCP/IP 43%. By route: fast 64%, worked 46%.
  - Abstention:
    - the one insufficient-evidence record was declined;
    - 6 false abstentions, all from the answer model (the check refused none), mostly where the needed data is in the question itself;
    - probes: 5 of 6 refused. The sixth declined in prose without the marker, so it is counted as missed.
  - Retrieval: MRR 0.579, recall@10 0.691, hit@10 0.857. TCP/IP is weak: recall@10 0.38.
  - Latency: p50 11.3 s, max 288 s. 6 worked answers were cut off.
  - Details in generation-design.md §3h.
- **Owner blind sample** (24 answers, `reports/calibration/test-2026-12-10`):
  - Exact agreement 83%, kappa 0.78; the 80% target is met.
  - 3 disagreements: owner P vs Claude W.
  - 1 code-definition case (TCP/IP Q1C, a correct decline: owner X, Claude C).
  - With the owner's codes, the test score is 55.8–57.1%.
  - The owner notes their codes are a second reading, not ground truth.
- **No configuration change follows from test results.** The findings are candidates that need new held-out questions:
  - false abstentions on question-supplied data;
  - the detector missing an unmarked refusal;
  - TCP/IP retrieval.

## 2026-12-10 — Fix 2: unmarked refusals (owner's choice)

- `citations.is_insufficient` now also counts a reply with no citation whose first paragraph says the question cannot be answered, or that the excerpts lack the topic.
- The student app now shows its "not enough evidence" notice for such replies too.
- **Tests:** 9 new cases; 309 pass; Ruff clean.
- **Checked against stored answers:**
  - Development and validation: of 1,286 answers, 5 change, all real refusals. No scored exam answer changes.
  - Test: only the HTTP/2 probe changes (diagnostic; the test result is not revised).
- Details in fix-log.md.

## 2026-12-10 — Fix 1: retry on refusal (owner's choice; not adopted)

- **What it does:** when the pre-answer check found the topic but the model still declines, the system asks once more, with a note (`retry-0.1`) saying that data given in the question is what to work on.
  - Code: `abstention_check.retry_messages`, `answering.py`.
  - Config: `configs/experiments/route-1.2-retry.json`.
- **Tests:** 7 new; 316 pass; Ruff clean.
- **Evaluation:** development and validation, cold; test was not used.
  - Exam score: development 59% → 61%, validation 56% → 57%.
  - False abstentions: 10 → 4.
  - Probes refused: 39 → 36 of 44. Three near-miss probes were answered with citations that don't support the answer.
- **Decision:** not adopted under the rule fixed before the runs (at least 38 of 44 probes). The default stays route-1.1; the retry is available but off.
- Details in generation-design.md §3i.

## 2026-12-11 — TCP/IP retrieval analysis (owner's choice)

- New development baseline: `retrieval-0.4` (MRR 0.641; TCP/IP 0.581, recall@10 0.606). It matches the earlier run exactly.
- **TCP/IP misses have mixed causes:**
  - a long shared scenario that drowns self-contained subquestions;
  - short subquestions that need that scenario;
  - different words (EUI-64);
  - command-syntax slides ranked too low.
- Seven query variants were tried (subquestion only, without context, without the figure, RRF fusions, removing duplicate pages). None improves TCP/IP.
- **Next candidate:** LLM query rewriting fused with the full query. Not started.
- Details in retrieval-design.md §5e.

## 2026-12-11 — Query rewriting experiment (owner's choice; not adopted)

- **What it does:** new retriever type `rewrite` (`retrieval/query_rewrite.py`). qwen3:8b writes one line of search terms (`rewrite-0.1`), which is searched separately and fused with the original query by RRF. It is used for search only.
  - Config: `configs/experiments/retrieval-0.10-rewrite.json`.
- **Tests:** 7 new; 323 pass; Ruff clean.
- **Development result:**
  - TCP/IP recall@10 0.606 → 0.773, hit@10 0.731 → 0.885.
  - Operating Systems recall@10 0.762 → 0.725, MRR 0.729 → 0.655.
  - Overall MRR 0.641 → 0.638.
- **Decision:** not adopted under the rule fixed before the run (no loss above 0.03 in another subject; overall MRR not lower).
- Details in retrieval-design.md §5f.

## 2026-12-11 — Stricter query rewriting (owner's choice; not adopted; line stopped)

- **What changed:** prompt `rewrite-0.2` (the one concept asked about, at most 6 terms, examples from outside the courses) plus a code cap of 6 terms.
  - Config: `configs/experiments/retrieval-0.11-rewrite-short.json`.
- **Tests:** 2 new; 325 pass.
- **Development result:**
  - MRR 0.641 → 0.594 overall.
  - TCP/IP recall@10 0.606 → 0.610.
  - Operating Systems recall@10 0.762 → 0.692.
- **Cause:** the model padded to 6 terms with related methods (LRU → LFU, FIFO, optimal).
- **Correction to the previous entry:** `rewrite-0.1`'s prompt examples came from the development misses, so its TCP/IP gain is likely partly an artefact.
- **Decision:** not adopted. Query rewriting with qwen3:8b is stopped. Details in retrieval-design.md §5g.

## 2026-12-11 — Deployment preparation (Phase 6; owner's choice)

- **Hardening, test first:**
  - `.streamlit/config.toml` (T12): Streamlit listened on every network interface unless `--server.address` was passed, and sent usage statistics by default. It now binds to 127.0.0.1 only, sends no statistics, runs headless, and hides error details and developer tools.
    - Checked by hand: `netstat` shows `127.0.0.1:8501` only, and the health endpoint answers.
  - The presenter shows Markdown images and links in answers as text and warns the student (T13: a fetched image URL could leak data if slide text steered the model). None of 1,473 stored answers changes.
  - 10 new tests; 335 pass; Ruff clean.
- **Resource benchmark** (`scripts/benchmarks/app_resources.py`, five questions written for it, none from an evaluation split):
  - Fast answers 3–6 s; a cold start 12.6 s.
  - Worked answer 145 s.
  - Two students at once are served in turn.
  - GPU peak 7.1 of 8 GB; Ollama RAM 2.4 GB.
- **Clean install:**
  - A fresh clone of `9f344df` in a new Python 3.12 environment installed and passed Ruff, 325 tests and `pip-audit` (no known vulnerabilities).
  - Finding: without the CUDA step, pip pulls torch 2.15.0 (CPU), against 2.14.1 locally. Documented as a re-ingestion risk.
- **Docs:**
  - setup-and-deployment.md: the runbook for a new machine (§6), measured resources (§7), known limitations (§8), and the app started from the project root.
  - threat-model.md T12 and T13.
  - README setup.

## 2026-12-11 — TCP/IP development papers drafted (owner's choice)

- **Papers:** UCCN2243_MAY2024 (27 records) and UCCN2243_SEPTEMBER2024 (21 records), both in the development split.
- **Done by Claude, following dataset-governance §2:**
  - Transcribed the scanned papers.
  - Proposed relevant-location labels.
  - Drafted reference answers from the cited slides only. Calculated values were computed in code.
- **Output:** private draft copies in `data/evaluation/authoring/drafts/`. Both pass the converter check (0 errors).
- **Insufficient evidence:** the two cable-type questions (MAY2024-Q1D, SEPTEMBER2024-Q1C) get no answer, following MAY2025-Q1C and MAY2026-Q1C.
- **Proposed exclusions:** new development records that repeat validation UCCN2243_OCTOBER2025 wording with the same expected answer. These are listed in each record's notes. Nothing is applied yet.
- **Status:** not reviewed. Owner review comes before any dataset build, label change or exclusion.

## 2026-12-11 — Operating Systems development papers drafted (owner's choice)

- **Papers:** UCCD2103_MAY2023 (33 records) and UCCD2103_DECEMBER2024 (37 records), both in the development split.
- **Done by Claude, as for the TCP/IP papers:**
  - Transcribed the scanned papers.
  - Proposed relevant-location labels.
  - Drafted reference answers from the cited slides only.
  - Computed all numbers in code: CFS, page traces, deadlock, paging, segmentation, buddy, disk scheduling and bit tables.
- **Output:** private draft copies. Both pass the converter check (0 errors).
- **Repeats:** every flagged match with a validation or test question uses new numbers, so it stays under the governance rule.
- **Borderline, owner decision:** two records whose wording differs from a validation question but whose expected answer is the same:
  - MAY2023-Q4A vs validation MAY2025-Q4A: the same deadlock table with the processes relabelled.
  - DECEMBER2024-Q5D-II vs validation MAY2025-Q5C-II: the same semaphore pattern with different names.
- **Status:** not reviewed.

## 2026-12-11 — OOSAD development papers drafted (owner's choice)

- **Papers:** UCCD2003_SEPTEMBER2024 (23 records) and UCCD2003_OCTOBER2025 (17 records), both in the development split.
- **Done by Claude, as for the TCP/IP and OS papers:**
  - Transcribed the scanned papers.
  - Proposed relevant-location labels.
  - Drafted reference answers from the cited slides only. Computed the PERT and CPM values in code.
- **Diagram questions:** each combined diagram question is one record, with the answer described in text, following the reviewed OOSAD papers.
- **Output:** private draft copies. Both pass the converter check (0 errors).
- **Converter warnings:** two warnings remain, SEPTEMBER2024-Q1C-II/III against test MAY2026-Q1C-II/III. The wording is the same, but the test table has different activities and numbers, so the records stay under the governance rule. Only the question tables were compared.
- **Borderline, owner decision:** development records whose wording differs from a validation or test question but whose expected answer is the same or overlaps. They are listed in each record's notes:
  - SEPTEMBER2024 Q1(b), Q1(d), Q4(c), Q5(a), Q5(e);
  - OCTOBER2025 Q2(d).
- **Status:** not reviewed.

## 2026-12-11 — Six development papers reviewed; dataset v0.8 built

- **Owner decision (kow, 2026-12-11):**
  - All six drafted development papers are accepted as drafted and marked `verified`, reviewer kow. The two cable-type questions stay `insufficient_evidence`.
  - All proposed exclusions and all borderline items are excluded. One more borderline record, TCP/IP SEPTEMBER2024 Q5(a)(i), was found during the build and excluded on the owner's decision: it gives the same values as a hex dump, so its answer equals validation OCT2025-Q5B-I.
- **Config:** `configs/evaluation_dataset.json` 1.3 adds 19 exclusions (8 exact repeats, 11 borderline).
- **Dataset eval-all-v0.8:** 385 records.
  - Development: 225 (was 86).
  - Validation: 82 and test: 78, both unchanged.
  - 139 records added, 0 changed.
  - Status: 381 verified, 4 insufficient_evidence.
- **Checks:** all six papers convert with 0 errors. The remaining cross-split ACTION REQUIRED warnings are same-wording-new-numbers records, checked against the question contexts.
- **Next:** re-run the retrieval and generation baselines on the larger development split. Validation and test stay untouched.

## 2026-12-12 — Project review, health check and housekeeping (owner's request)

- **Health check on this computer** (RTX 4060 8 GB, 32 GB RAM, Ollama 0.40.21 desktop server with flash attention and q8_0):
  - 335 tests pass; Ruff clean.
  - One fast question per subject answered with citations in 5–13 s.
  - A worked calculation question took 62 s on the GPU (qwen3:8b, 16k context, 100% GPU, 7.4 of 8.2 GB).
  - The Streamlit app answered its health check and was reachable on 127.0.0.1:8501 only.
- **Housekeeping (owner decisions 2026-12-12):**
  - `constraints.txt` now pins torch 2.14.1 and torchvision 0.29.1. A missed CUDA step now gives the same torch version as here, on the CPU, instead of a newer build. A dry-run install resolves.
  - Deleted the leftover `.venv-py310` environment.
  - Removed five Ollama models this project doesn't use: qwen3:4b, qwen2.5-coder:7b, llama3.2:3b, llama3, nomic-embed-text. `scripts/benchmarks/ollama_fit.py` still names qwen3:4b as a default; pull it again only to repeat that benchmark.
- **Docs:** the runbook quotes the v0.8 development MRR (0.648). retrieval-design.md §5h records the v0.8 retrieval baseline per subject.
- **Running:** the `route-1.1` generation baseline on the 225 development records of v0.8.

## 2026-12-13 — Older papers: inventory and new holdout split (owner decisions)

- **Inventory of 15 older papers** the owner added (5 per subject, 2021–2024):
  - All are scans with no text layer, so each was OCR'd locally with the project's RapidOCR. The marks add up to each paper's total.
  - Each paper's subquestions were compared with all existing records (question text only).
  - **Findings:**
    - TCP/IP repeats heavily: several questions reuse development questions with identical numbers (IP fragmentation with 4000 bytes and 4 bytes of options, IPv6 autoconfiguration, TCP zero window, network tap).
    - OS mostly reuses question types with new numbers.
    - The 2021 OS papers use per-student numbers ("Let X be the last digit of your index number").
    - OOSAD implementation-phase questions (project manager roles, black-box testing, user documentation) are not in the current notes.
- **Owner decisions:**
  - Label a balanced subset of 11 papers: OOSAD MAY2023, SEP2023, MAY2024; OS MAY2022, DEC2022, DEC2023; TCP/IP all five.
  - Put them in a new **holdout** split, kept back only to confirm future changes.
- **Code (test first):**
  - `DatasetSplit` gains `holdout`. The change is additive, so the schema stays `eval-record/0.1`.
  - The retrieval, generation and abstention evaluators refuse `test` and `holdout` unless `--allow-test` is given (`HELD_OUT_SPLITS`). `eval_retrieval.py --split` accepts `holdout`.
  - 4 new tests; 338 pass; Ruff clean.
- **Config:** `configs/evaluation_dataset.json` 1.4 lists the 11 papers as holdout.
- **Docs:** data-schema.md (split values) and dataset-governance.md (holdout rules, unused papers, repeat handling).
- **Next:** draft the 11 papers (transcription, labels, reference answers) for owner review, about 215 records after repeats.

## 2026-12-13 — TCP/IP holdout papers drafted (owner's request)

- **Drafted the 5 TCP/IP holdout papers** (APRIL2021, MAY2022, SEPTEMBER2022, MAY2023, SEPTEMBER2023) for owner review: **103 records**.
  - Questions were transcribed from the OCR and checked against the page images.
  - Subnet, summary-route, IPv6 and fragmentation values were computed in Python.
  - Each record cites the slides it relies on.
  - All five pass `convert_docx_to_jsonl.py --check` with 0 errors. The warnings are empty answers on proposed exclusions and expected near-duplicates.
- **Repeats are heavy.** 47 records are proposed for exclusion, without answers, because they repeat development, validation or test questions with the same expected answer. Examples:
  - all of MAY2022 Q1 (= development MAY2024 Q1);
  - the 4000-byte fragmentation questions;
  - parts of SEPTEMBER2023 Q2/Q3 (= the test paper MAY2026's Q2/Q3).
- **Borderline (4):** repeats that differ only slightly. Each has an answer and a proposed exclusion, so the owner can decide either way.
- **Insufficient evidence (2):** MAY2022 Q4(a), iptables to Cisco ACL. No slide shows ACL filtering or `ip access-group`.
- **Figure readings for the owner to check (3):**
  - SEPTEMBER2022 Q1(b): which router is the gateway for Areas 3/4;
  - SEPTEMBER2023 Q1(a): link areas;
  - MAY2023 Q2(c): the HTTPS server's address is not given.
- MAY2023 Q3 repeats holdout MAY2022 Q3 with the same numbers. Both copies are kept because near-duplicates in the same split are allowed.
- Nothing is converted into `data/evaluation/records/` yet; that waits for the owner's review.
- **Next:** owner review of the TCP/IP drafts; then draft the 3 OS and 3 OOSAD holdout papers.

## 2026-12-13 — Operating Systems holdout papers drafted (owner's request)

- **Drafted the 3 OS holdout papers** (MAY2022, DECEMBER2022, DECEMBER2023) for owner review: **110 records** (39 + 37 + 34), 98 of them with answers.
  - Questions were transcribed from the OCR and checked against the page images; figures were read from high-resolution crops.
  - Every calculated answer was computed in Python: round-robin timeline, CFS, page-replacement traces, disk scheduling, banker's, deadlock detection, abort order, page tables, paging, segmentation and buddy.
  - Conventions follow the reviewed records, for example SCAN reversing at the last request, the C-SCAN return being counted, buddy allocation by best fit with the lowest address first, and free frames being used first.
  - All three pass `convert_docx_to_jsonl.py --check` with 0 errors.
- **Proposed exclusions (11), without answers:**
  - the 7-state diagram (twice);
  - the critical section, deadlock and race condition definitions;
  - MAY2022 Q1(b)(v) (= test DECEMBER2025-Q1A-VI);
  - DECEMBER2023 Q1(a)(i)-(iv) (= development MAY2024 Q1(b));
  - DECEMBER2023 Q1(b)(i) (= the test and validation "name the system" question).
- **Borderline (17):** each has an answer and a proposed exclusion. Most are 1-mark state transitions whose expected answer matches an earlier record for the same event. The others:
  - the 64 KB maximum process size (= test DECEMBER2025-Q4C);
  - consolidation with fixed-size blocks;
  - ADAS emergency braking;
  - the disk-cache question;
  - the Loader/Launcher semaphores (same pattern as development MAY2024-Q5D).
- **Insufficient evidence (1):** DECEMBER2022 Q3(a)(iv), whether SSTF suits an SSD. The notes never explain SSD access time.
- **For the owner to check (5 records, plus notes on ambiguous questions):**
  - two figure readings (index-block contents);
  - DECEMBER2023 Q2(a), where the figure does not fix unique nice values; the draft uses 0, 0, -3;
  - DECEMBER2023 Q2(b)(ii), the clock convention when a free frame exists but the arrow points elsewhere.
- **Ambiguous questions noted in the drafts:**
  - the MAY2022 round-robin assumptions;
  - two "which nice value" questions;
  - DECEMBER2022 Q4(a)(ii), "with the scheme": 32 KB or 16 MB + 32 KB;
  - DECEMBER2023 Q3(d), which is partly inference.
- Nothing is converted into `data/evaluation/records/` yet; that waits for the owner's review.
- **Next:** owner review of the OS (and TCP/IP) drafts; then draft the 3 OOSAD holdout papers.

## 2026-12-13 — OOSAD holdout papers drafted (owner's request)

- **Drafted the 3 OOSAD holdout papers** (MAY2023, SEPTEMBER2023, MAY2024) for owner review: **59 records** (18 + 19 + 22), 38 of them with answers.
  - Questions were transcribed from the OCR; garbled lines were checked against the page images.
  - Each diagram question is one record, and its answer describes one possible diagram in text (the OOSAD convention).
  - The MAY2024 Q1(c) NPV (RM 3,785.60) and break-even point (3.84 years) were computed in Python and laid out like the reviewed NPV records.
  - All three pass `convert_docx_to_jsonl.py --check` with 0 errors.
- **Proposed exclusions (17), without answers:** most are count-only repeats of development, validation or test questions. They cover:
  - methodology-selection factors;
  - non-functional requirement types;
  - class/method optimisation;
  - UI principles;
  - architectural views (twice);
  - encapsulation vs information hiding;
  - design metrics (twice);
  - normalisation (twice);
  - design-strategy factors;
  - physical-architecture factors;
  - functional vs non-functional requirements;
  - requirements-determination factors;
  - DFD components;
  - high- vs low-level network diagrams.
- **Borderline (10):** each has an answer and a proposed exclusion.
  - Phased vs throwaway prototyping (twice; the converter flags SEPTEMBER2023 Q1(c) against development MAY2025-Q1A, waterfall vs throwaway).
  - Custom development vs outsourcing.
  - Object persistence formats.
  - The four RUP phases with deliverables.
  - Aesthetics, consistency and minimal user effort (flagged against development SEPTEMBER2024-Q5A).
  - Hardware and software architectural components.
  - Meaning of encapsulation.
  - Server-based vs client-server on security and ease of development.
  - Interface structure vs standards design.
- **Insufficient evidence (4):** the notes don't cover these:
  - project-team motivation;
  - three types of user documentation;
  - system request elements;
  - the project manager's tasks during coding.
- **MAY2024 Q1(c)(ii) is kept under the new-numbers rule:** it has the same wording as validation DECEMBER2025-Q1B-II (similarity 1.00), but new cash flows.
- **For the owner to check:**
  - every diagram design (15 records);
  - MAY2023 Q1(e), where "business requirement improvement" is read as BPI;
  - SEPTEMBER2023 Q1(f), scope creep, which has only partial evidence;
  - SEPTEMBER2023 Q3(b), where the items say "champion recruitment process", a misprint;
  - SEPTEMBER2023 Q4(a), where the stem says activity diagram but the items ask for a sequence diagram;
  - the assumed marks splits for MAY2024 Q3(c) and Q4(a).
- Nothing is converted into `data/evaluation/records/` yet; that waits for the owner's review.
- **Next:** owner review of the TCP/IP, OS and OOSAD holdout drafts. Then apply the decisions:
  - verify the records as kow;
  - convert them to records;
  - add the exclusions to the config;
  - build the next dataset version.

## 2026-12-13 — Holdout papers reviewed; dataset v0.9 built

- **Owner decision (kow, 2026-12-13):**
  - All 11 holdout drafts (TCP/IP 5, OS 3, OOSAD 3) are accepted as drafted and marked `verified`, reviewer kow.
  - Records with no answer are `insufficient_evidence`.
  - All proposed exclusions and all borderline items are excluded.
- **Conversion:** 272 records, 0 errors.
  - The remaining cross-split ACTION REQUIRED warnings are on kept records with the same wording but new numbers, figures or scenarios. Each one was checked against the question contexts.
- **Config:** `configs/evaluation_dataset.json` 1.5 adds 106 exclusions (75 repeats, 31 borderline).
- **Dataset eval-all-v0.9:** 551 records.
  - Holdout: 166 new records (OOSAD 32, OS 82, TCP/IP 52); 159 verified, 7 insufficient_evidence.
  - Development 225, validation 82 and test 78 are unchanged; all 385 existing records are identical to v0.8.
- **Checks:** 338 tests pass; Ruff clean. dataset-governance.md §4 records the holdout exclusions.
- **Holdout use:** only to confirm a configuration that development has already chosen. Evaluators refuse it without `--allow-test`.
- **Running:** the `route-1.1` generation baseline on the v0.8 development split. Development is unchanged in v0.9, so the baseline holds for both.

## 2026-12-13 — Chunking study prepared: parent-child retrieval (not yet run)

- **Design and decision rule** recorded in retrieval-design.md §5i before any run.
  - Slides have one heading level and about 55 words, so heading or paragraph chunks are not a fair standalone comparison.
  - The study tests parent-child (small-to-big) retrieval: search 20–80-word child chunks, return their pages.
- **Code (test first):**
  - `child_chunks()` in `retrieval/chunking.py`.
  - The `parent_child` retriever type (`ParentChildRetriever`, optional RRF with the page ranking).
  - `build_retriever(documents=...)`, passed by the retrieval evaluator and the answering service.
  - The default configuration is unchanged.
- **Configs:** `retrieval-0.12-parent-child` and `retrieval-0.13-parent-child-rrf`.
- **Checks:** 10 new tests; 348 pass; Ruff clean.
- **Next:** run both configs on development once the generation baseline has finished. Ollama is busy until then, and embedding the 3,147 children needs it.

## 2026-12-13 — Retrieval-vs-answer tables in the scoring tool

- `score_generation_run.py` now also prints the answer score by where the first answer slide sits in the model's context (S1–S3, S4+, not in context) and by whether the answer cited it.
  - `answer_scores.context_groups()` and `top_relevance()` do the grouping, using the labels of the dataset named in the report.
  - Score files are not changed.
- **Checks:** 3 new tests; 351 pass; Ruff clean.
- **First look, on the already-reported `route-1.1` test run** (nothing tuned on it):
  - 61% with the answer slide in S1–S3, 50% in S4+, 33% when it was not retrieved.
  - 75% when the answer cited the answer slide, 24% when the slide was in the context but not cited.
  - Of the 78 answers, 12 lacked the answer slide in the context. 21 had it but did not cite it, including 4 abstentions and 5 cut-off answers.
- **Next:** the same tables for the development baseline (generation-design.md §3).

## 2026-12-13 — Development generation baseline scored; chunking study run

- **Generation baseline** (`route-1.1`, v0.8 development, 225 records; Ollama 0.40.21; generation-design.md §3j). Claude's reading: 81 carried over, 19 cut-offs scored T, 125 read.
  - **56%** overall: OOSAD 83%, OS 44%, TCP/IP 49%. Fast route 70%, worked route 40%. Calculation 33%.
  - Retrieval vs answer: 62% with the answer slide in S1–S3, 46% in S4+, 27% when it was not retrieved (28 answers).
  - Retrieval accounts for at most about 4 points. Most of the lost marks occur with the slide already in context: wrong calculations, 19 cut-offs, and 15 wrongful declines.
- **Runtime change, not made by us:** the Ollama desktop app updated itself to **0.40.22** at 20:35, with the same embedding model digest. A rerun of `retrieval-0.4` on 0.40.22 reproduced §5h exactly. The earlier generation runs were on 0.40.21.
- **Chunking study** (retrieval-design.md §5i, decision rule fixed beforehand):
  - `retrieval-0.12-parent-child` **passes**: TCP/IP recall@10 rose from 0.543 to 0.640 (13 records better, none worse) and TCP/IP MRR from 0.541 to 0.574. Overall MRR is level at 0.648 and recall@10 rose from 0.742 to 0.754. OOSAD and OS lose 0.024 and 0.018 of recall@10, within the 0.03 limit.
  - `retrieval-0.13-parent-child-rrf` **fails** the gain rule (TCP/IP MRR 0.565, recall@10 0.553).
- **Defaults unchanged.** Next under the rule: one cold development generation run with `retrieval-0.12`, about 3–4 h, which needs the owner's go-ahead.

## 2026-12-13 — Per-question tracing (roadmap item 5, first part)

- **Running meanwhile:** the cold development generation run of `route-1.3-pc` (`route-1.1` with `retrieval-0.12-parent-child` on both routes; configs `gen-0.20-pc` and `gen-0.21-think-long-pc`). This is §5i rule step 4, started on the owner's go-ahead at about 21:05 on Ollama 0.40.22 with flash attention and q8_0.
- **New `observability/tracing.py` (written test first):**
  - `answer_trace()` and `error_trace()` build one JSON line per question: retrieved chunk IDs, pages, ranks and scores; which were cited; route and rule; config, prompt, retrieval and model versions; timings; tokens; truncation; abstention-check verdict.
  - `TraceWriter` appends to `data/traces/<date>.jsonl`. A write failure is logged, never raised.
  - Never stored: evidence text, reasoning, tracebacks. `include_text=False` also drops the question and answer text (a SHA-256 of the question is kept).
- **Wiring:** `scripts/ask.py` writes a trace per question by default (`--trace-dir`, `--no-trace`). `data/traces/` is gitignored. The app is unchanged.
- **Checks:** 8 new tests; 359 pass; Ruff clean. ask.py was not run end to end, because Ollama is busy with the generation run.
- **Next:** app wiring and an "Evidence and retrieval details" panel (roadmap 5, second part).

## 2026-12-13 — App tracing and the "Evidence and retrieval details" panel (roadmap item 5, second part)

- **App:**
  - `streamlit_app.py` traces every question, or failure, to `data/traces/` (`--no-trace`, `--trace-dir`).
  - Under each answer, a collapsed **Evidence and retrieval details** panel shows every retrieved slide in rank order with its score and whether it was cited, then the route and rule, versions (config, prompt, retrieval, model), abstention-check verdict, timings, tokens, cut-off, and the trace ID.
  - The panel is built from the trace record, so what is shown is what is stored.
- **Code:**
  - `presenter.retrieval_details()` is a pure display rule.
  - `load_answerer` now also returns the retrieval config version.
  - The app smoke test's expander list now includes the panel, an intended change.
- **Checks:** 8 new tests (4 presenter, 4 app); 367 pass; Ruff clean. The live app was not started, because Ollama is busy with the generation run.
- **Docs:** setup-and-deployment §6 covers traces and the flags; the architecture table is updated.

## 2026-12-13 — Streaming answers in the app (roadmap item 6)

- `OllamaChat.generate(on_stream=...)` reports each piece of the Ollama stream as `thinking` or `answer`. The answering layer passes it to the answer model only (not the abstention check or a retry). Without the callback, behaviour is unchanged, so evaluation runs are unaffected.
- **App:**
  - The answer appears as it is written, redrawn at most every 0.15 s.
  - On the worked route, a "Working through the problem…" note shows while the model reasons. The reasoning text itself is never shown.
  - The checked final answer, with citations, warnings and the details panel, replaces the live text. On an error, the partial text is cleared.
- **Security (threat model T5):** the live text goes through the same link and image guard as the final answer (`presenter.streaming_view`), and an inline `<think>` block is hidden even while still open.
- **Checks:** 7 new tests, and the app smoke tests now stream; 374 pass; Ruff clean. The live app has not been checked yet; Ollama is busy with the generation run.

## 2026-12-13 — Answer judge designed (roadmap item 4)

- `docs/design/judge-design.md` describes a local triage judge (qwen3:8b, thinking off, JSON output):
  - key-point correctness, mapped to C/P/W by a fixed rule;
  - faithfulness and citation support, checked claim by claim against the supplied excerpts.
- **Calibration split by question:**
  - tuned on Claude-scored answers to the 86 original dev records;
  - checked once on the 111 answered records among the 139 newer dev records;
  - then checked once against the owner's 48 blind codes.
- **Decision rule:** at least 70% exact agreement with the owner, kappa at least 0.6, and not more lenient.
- **Owner decision (kow):** the recommended options are approved: the 48 codes as a one-time human check, the thresholds above, qwen3:8b only, and correctness plus faithfulness in v1.
- **Not implemented yet.** No code changed.

## 2026-12-13 — Answer judge: correctness part built (judge-design.md steps 1–2)

- `OllamaChat` takes an optional `format` (a JSON schema) for structured output. Answer generation does not use it.
- **`evaluation/judge.py`:**
  - prompt `judge-correct-0.1`: one verdict per key point (present, partial or absent), equivalent wording accepted, the answer passed as quoted data;
  - replies are validated against the schema and matched by point number;
  - the fixed rule derives C/P/W, with the minor-point allowance from evaluation-framework.md §4a;
  - X, T and `insufficient_evidence` records are skipped;
  - a bad reply is recorded as a failure, not raised;
  - `judge_rows` resumes a stopped run, and `compare_with_reader` gives agreement, kappa, the judge-higher and judge-lower counts, and the disagreements.
- **`scripts/judge_generation_run.py`** writes `<run>.judge.json` (private) after every answer and prints agreement with Claude's scores. It supports `--only-records-in`, `--skip-records-in` and `--limit`.
- **Checks:** 24 new tests with fake models; 398 pass; Ruff clean. The judge has not run on real answers yet; Ollama is busy with the generation run.
- **Next:**
  - tune on the 86-record pool (judge-design.md §5);
  - the faithfulness part;
  - then the one-time Check and human-check runs.

## 2026-12-13 — Answer judge: faithfulness part built (judge-design.md §2b)

- **`evaluation/judge.py`:**
  - prompt `judge-faith-0.1`;
  - `split_claims` (by code: sentences and list items with their `[S…]` labels; at most 30 claims);
  - `excerpts_for_row`, which rebuilds the excerpt text the model saw;
  - `judge_faithfulness`, which computes faithfulness (supported claims / claims) and citation support (cited claims that their excerpts support / cited claims) and lists the unsupported claims.
- **Shared code:** `judge_rows` now takes a per-row function, so both parts share the resumable loop. The script has `--part correctness|faithfulness`. `answering.source_units()` is shared with the answer path.
- **Generation reports** now store each evidence item's `chunk_id` (previously only its location).
- **Offline checks on development reports** (code only, no model):
  - the claim split gives a median of 5 claims per answer;
  - every one of the 1,800 evidence items in the dev baseline resolves to its slide text, and 16 split slides are joined.
- **Checks:** 10 new tests; 408 pass; Ruff clean. Not yet run with the model.

## 2026-12-13 — Judge tuning pool built (judge-design.md §5)

- **Code:** `judge.pool_items` and `build_pool` (distinct answered items, C/P/W only, at most one answer per record, codes filled in turn from a seed), plus `scripts/make_judge_pool.py`, which accepts development runs only and checks for one chunking version.
- **`judge-pool-v1`** (private, in reports/):
  - 60 answers (20 C, 20 P, 20 W) from the 10 Claude-scored dev runs on the 86 original records, seed 13;
  - OS 25, TCP/IP 21, OOSAD 14; 16 calculation answers;
  - no record overlaps the 139-record Check set.
- **Checks:** 2 new tests; 410 pass; Ruff clean.
- **Next:** tune `judge-correct-0.1` and `judge-faith-0.1` on the pool once Ollama is free, after the route-1.3-pc run, its scoring and the probe check.

## 2026-12-13 — Hybrid re-check planned (retrieval-design.md §5j)

- **Code (test-first):** weighted RRF, through `reciprocal_rank_fusion(weights=…)` and a per-component `"weight"` in hybrid configs (default 1).
- **Configs:**
  - `retrieval-0.14-bm25`;
  - `retrieval-0.15-hybrid` (equal weights, CPU dense queries);
  - `retrieval-0.16-hybrid-w` (BM25 at 0.5, fixed in advance).
- **Decision rule** written before the runs: the same thresholds as §5i against §5h. If a hybrid passes, a combined config (parent-child dense plus BM25) is measured next, and only one retrieval change goes to generation at a time.
- **BM25 alone** (reference, no Ollama needed): MRR 0.403 and recall@10 0.534 against dense 0.648 and 0.742. It beats dense on recall@10 for 8 TCP/IP, 5 OS and 1 OOSAD records, so a hybrid could help TCP/IP.
- **Next:** the two hybrid runs, once Ollama is free.
- **Checks:** 2 new tests; 412 pass; Ruff clean.

## 2026-12-13 — Small fixes from the project review (fix list items 3–6)

- **Line endings (item 6):** 80 tracked files had CRLF only in their working copies (the index was already LF, `.gitattributes` `eol=lf`). They were converted to LF, and `git add --renormalize .` refreshed the index with no content change. The cause was mostly Python edit scripts writing in text mode on Windows; they now write with `newline=''`.
- **Empty `api/` package (item 3):** removed on owner approval; nothing imported it. It is created when a second client needs it (ADR-0001). system-architecture.md is updated. The empty `config/` placeholder was then removed too, on owner approval; pipeline configs stay JSON files under `configs/`.
- **Already done earlier, found while checking:**
  - `.venv-py310` was deleted on 2026-12-12 (item 5); the runbook's environment row is now updated;
  - torch 2.14.1 and torchvision 0.29.1 are pinned in `constraints.txt` since 2026-12-12 (item 4).
- **Checks:** 412 pass; Ruff clean.

## 2026-12-14 — Parent-child retrieval in generation: route-1.3-pc scored and probes checked (retrieval-design.md §5i, rule step 4)

- **Run:** `route-1.3-pc` (`route-1.1` with `retrieval-0.12`), development `eval-all-v0.8`, 225 records, cold, Ollama 0.40.22. Report `20261214-005518-route-1.3-pc`.
- **Scoring (Claude's reading, not blind to the run):** 24 carried over, 17 cut off (T), 184 read.
  - **58%** against the route-1.1 baseline's 56% (C106 P48 W37 X17 T17).
  - TCP/IP 49% → 59%; OOSAD 83% → 84%; OS 44% → 42%.
  - Per record: 26 better and 21 worse.
- **Abstention probes (development):** 26 of 29 refused, the same as route-1.1.
- **7-state analysis:** the OS questions on the process models are flat (6 points in both runs). The 7-state diagram slide never uses the term "7-state", so it ranks 16th–19th with either retriever. A labelled alias or a glossary is a possible fix, not started.
- **Status:** §5i rule steps 1–4 pass. Adopting `retrieval-0.12` as the default is the owner's decision (step 5); validation would be used once to confirm.

## 2026-12-14 — route-1.3-pc becomes the default; validation confirmation passed (retrieval-design.md §5i)

- **Owner decision:** adopt `retrieval-0.12-parent-child` in the default generation config (`configs/generation.json` = `route-1.3-pc`), subject to one validation check fixed in advance.
- **Validation run:** 82 records, cold. Exam score (Claude's reading) **56.1%** against route-1.1's 55.5%; probes 13/15 refused against 13/15. Both conditions pass, so the default stays.
- **Caveat:** no gain on validation; TCP/IP flat (54% → 52%), OOSAD up, OS down slightly; 14 records better, 11 worse. Validation has now been used for four decisions.
- **Also today:** course glossary code (`retrieval/glossary.py`, §5k) committed; glossary-0.1 (39 entries, private) approved by the owner; the development retrieval check `retrieval-0.17-pc-glossary` is running.

## 2026-12-14 — Course glossary retrieval check (retrieval-design.md §5k): rule not met

- **Run:** `retrieval-0.17-pc-glossary` (glossary-0.1, 39 entries) on development v0.9, 223 records.
- **Result:** MRR 0.648 → 0.688 and recall@10 0.754 → 0.781 overall. The 60 touched records gain +0.101 recall@10 (19 better, 10 worse). The 163 untouched records are identical.
- **Rule step 3 fails:** OOSAD recall@10 0.8275 → 0.8234, caused by the `oosad-dfd` entry (2 records worse, none better). No generation run.
- **Fix found by the run:** writing a retrieval report for a glossary config raised KeyError 'k1'. Regression test added; fixed in `retrieval_eval.py` (commit c5ee482).

## 2026-12-15 — glossary-0.2 (retrieval-design.md §5k): rule steps 1–4 met

- **glossary-0.2** = glossary-0.1 without `oosad-dfd`, removed on owner instruction. Retrieval on development: MRR 0.648 → 0.688, recall@10 0.754 → 0.786, every subject at or above `retrieval-0.12`.
- **Generation** (`route-1.4-pc-glossary2`): only the 56 touched records were run, and the other 167 carry over. **58.9%** against route-1.3-pc's 57.8% (Claude's reading). OOSAD 84% → 86%, OS 42% → 45%, TCP/IP 59% → 56%. False declines 17 → 10.
- **Probes:** 26/29 refused, unchanged.
- **Status:** rule met. The gain is small and mixed by subject. **Owner decision: not adopted yet**; the default stays route-1.3-pc. Revisit with new exam papers.

## 2026-12-15 — Hybrid re-check (retrieval-design.md §5j): not adopted

- `retrieval-0.15-hybrid` (equal weights): MRR 0.648 → 0.544, recall@10 0.742 → 0.670. Fails both rule steps.
- `retrieval-0.16-hybrid-w` (BM25 at 0.5): MRR 0.567, recall@10 0.716. TCP/IP recall@10 rises 0.543 → 0.593, but MRR falls in every subject and OOSAD recall@10 falls 0.852 → 0.735. Fails step 2.
- No combined config and no generation run follow. Dense retrieval (parent-child) stays the default.

## 2026-12-15 — Answer judge tuned and checked once (judge-design.md §8, §10): diagnostic only

- **Tuning** on `judge-pool-v1` (60 answers, Claude's codes): 0.1 51% → **0.2 64%** (kappa 0.46) → 0.3 58% (quoted evidence) → 0.4 65% (0.2 with thinking on, 5× slower). 0.2 frozen.
- **Code:** a retry with feedback for unusable judge replies; the quoted-evidence check (0.3 only); `--think`. 440 tests pass.
- **One-time checks with 0.2:**
  - check set vs Claude: 84%, kappa 0.74 (rule met);
  - human check vs the owner: **59%, kappa 0.37** (rule 70% / 0.6 not met).
- **Decision:** the judge stays a diagnostic. Every reported score stays a human or Claude reading.

## 2026-12-15 — Live app check with the route-1.3-pc default

- **Server:** `streamlit run src/ai_answerme/ui/streamlit_app.py` started on 127.0.0.1:8501 and the health check returned 200. Stopped afterwards.
- **Four questions** through the app (Streamlit AppTest), Ollama 0.40.22:
  - OOSAD, aggregation vs generalization: fast, 4.5 s, correct.
  - OS, process control block: fast, 5.1 s, correct.
  - TCP/IP, `ip nat inside` / `outside`: worked (the "commands" rule), 14.7 s, correct.
  - OS, SSTF calculation: worked, 73.2 s, **wrong**.
- **App behaviour:** every answer showed "Configuration: route-1.3-pc" and its route, with 9 evidence expanders, no errors, and a trace line in `data/traces/`.
- **The wrong answer:** the model copied the average seek length (27.5) from a slide's worked example and gave the arrival order as the service order. The SSTF order is 90, 58, 55, 39, 38, 18, 150, 160, 184. This is the known weakness of calculation answers (26–36% on development and validation), not an app fault.

## 2026-12-15 — Holdout confirmation planned (retrieval-design.md §5l; owner decision)

- **Plan:** the unused holdout split (166 records, 11 older papers) confirms the two open decisions once each: parent-child search (the default) and glossary-0.2.
- **Owner decision:** search comparison first, then `route-1.3-pc` on all 166 records, then the glossary version on the touched records only. `route-1.1` is not run on the holdout.
- **Rules:** fixed in §5l and committed before any holdout run.


## 2026-12-16 — Holdout confirmation done (retrieval-design.md §5l; generation-design.md §3k)

- **Search (A):**
  - **A1 met:** parent-child search is confirmed. Recall@10 went from 0.662 to 0.688; TCP/IP rose from 0.480 to 0.567.
  - **A2 not met:** glossary-0.2 is not confirmed. On the 41 records it changes, 6 got better and 6 worse, and MRR fell. So the glossary answers (B2) were not run.
- **Answers (B1):** `route-1.3-pc` on all 166 holdout records, cold, 3 h 39 min. The held-out score is **52.1%** (Claude's reading).
  - By subject: OOSAD 64%, OS 52%, TCP/IP 45%.
  - Calculations: 43%. 18 answers were cut off.
  - The holdout has more calculations (37% of records) than the other splits. Earlier scores on other splits: development 58%, validation 56.1%, test (`route-1.1`) 55.1%.
  - Abstention: 2 of 7 insufficient_evidence records were declined; 6 answerable questions were declined (X).
- **Outcome:** parent-child search stays the default. glossary-0.2 is not recommended. The holdout is used up for these two decisions, and no change is made from it.

## 2026-12-17 — Answer-model screen: qwen3.5:9b and deepseek-r1:8b (generation-design.md §3l)

- **Why:** calculations are the weakest question type (33% on development, 43% on the holdout). Larger models do not fit the RTX 4060 (8 GB):
  - DeepSeek V4/V4.1 Flash: the smallest GGUF is 82.5 GB, and a hosted API would send private material out;
  - Qwen3.5-35B-A3B: about 21 GB.
- **Screen:** the owner approved pulling `qwen3.5:9b` and `deepseek-r1:8b`. The protocol was fixed before the runs. Each run used 60 development records (40 calculations), cold, with only the model changed from `route-1.3-pc`.
- **Results (Claude's reading):** both fail the rule (at least 50.0% overall, and calculations not below 38.8%).

  | Model | Score | Calculations |
  |---|---|---|
  | qwen3:8b (baseline) | 45.0% | 38.8% |
  | qwen3.5:9b | 24.2% | 11.3% |
  | deepseek-r1:8b | 20.8% | 10.0% |

  - qwen3.5:9b declined 30 answerable questions: it treats data given in the question as outside the excerpts.
  - deepseek-r1:8b keeps reasoning with thinking off. 4 fast-route answers came back empty, and 21 answers were cut off in all.
- **Outcome:** qwen3:8b stays the answer model, and neither candidate gets a full development run. The two models (6.6 GB and 5.2 GB) are still installed in Ollama.

## 2026-12-18 — Calculation plan E1: cut-off rescue not adopted (calculation-improvement-design.md)

- **Housekeeping:** the owner asked to remove both screen models, and `qwen3.5:9b` and `deepseek-r1:8b` are now deleted from Ollama. The calculation plan (E1 cut-off rescue, E2 question-data-first prompt) was committed with both rules fixed before any run.
- **Code:**
  - `OllamaChat` now keeps the thinking text.
  - Optional one-call rescue `rescue_on_length` (prompt `rescue-0.1`) when a worked answer is cut off. It is recorded as `cutoff_rescue` in the report and trace, and flagged in the UI.
  - `eval_generation.py --records` runs a list of record IDs while keeping earlier-part prompts built from the whole dataset file.
  - The 60-record model screen (§3l) used a subset file, so a few multi-part prompts there may differ from the baseline. That does not change its conclusion: both models were about 20 points lower.
  - 448 tests pass; Ruff is clean.
- **Run:** `route-1.7-pc-rescue` on the 17 cut-off development records plus 3 controls, cold.
- **Result (Claude's reading):**
  - The rescued answers score 21.9% (0 C, 7 P, 6 W, 3 X over 16), below the 40% rule, so E1 is **not adopted**.
  - Controls identical: passes.
  - Worked p95 latency 290 s → 298 s: passes.
  - The rescued answers often contradict or discard the working. 3 became false abstentions.
- **Next:** E2 (prompt `answer-0.7`, development worked route, about 2.5–3 h) against the unchanged `route-1.3-pc` baseline.

## 2026-12-23 — E2 scored; README rewritten; CI audit exceptions

- **E2, question data first** (`route-1.8-pc-qdata`, prompt `answer-0.7`; calculation-improvement-design.md): the worked route scores 49.0% against 44.2%, and calculations 43.4% against 39.6% (Claude's reading). The rule is met, but narrowly: the 95% interval of the difference is -1.4 to +11.5 points, and the gain is all in Operating Systems. Not adopted; the owner decides, and one confirmation is still needed.
- **README:** rewritten for newcomers, with a screenshot made from invented notes.
- **CI:** the run for the README push failed on two newly published advisories (`pillow` CVE-2026-137940, `transformers` CVE-2026-145808), not on the README. Neither affected feature is used here. CI now ignores these two IDs only, with the reasons and removal conditions in threat-model.md (T10).

## 2026-12-23 — E2 failed the validation check; Ollama 0.40.25 changes answers

- **Runtime guard failed:** Ollama had updated itself from 0.40.22 to 0.40.25, and all 6 guard answers differed from the old baseline. The owner approved a new baseline on 0.40.25.
- **Runs:** `route-1.3-pc` and `route-1.8-pc-qdata`, cold, 46 validation worked records each, about 2 h 25 min in total. The version stayed at 0.40.25, and the 6 guard answers repeated word for word.
- **Result (Claude's reading):** baseline 58.7%, E2 57.6%; calculations 55.3% vs 47.4%; TCP/IP 61.9% vs 52.4%; X 0 vs 2; T 3 vs 5. Four of the five conditions fail, so E2 is not confirmed. Details: calculation-improvement-design.md, "E2 validation result".
- **Decision (owner):** E2 is not adopted. `route-1.3-pc` stays the default.
- **Runtime effect:** the unchanged default moved from 51.1% to 58.7% on these records after the update. This is one run of each, so it is not evidence that the new version is better, but scores from different Ollama versions should not be compared.
- **Next:** search-improvement-design.md proposes a larger search model (S1) and 12 slides instead of 8 (S2). The owner approved the plan, the model download and the search test; the answer runs are asked for separately.

## 2026-12-23 — Search plan S1: larger search model failed its search rule

- **Test:** `qwen3-embedding:4b` instead of `:0.6b` in the default parent-child search (`retrieval-0.19-pc-emb4b`), development, 223 records, Ollama 0.40.25.
- **Result:** recall@8 0.670 against 0.733, MRR 0.542 against 0.649, lower in all three subjects. Speed was acceptable (1.9 s median query on the CPU). No technical fault was found; incomplete labels may explain part of the gap. Details: search-improvement-design.md, "S1 result".
- **Decision under the rule:** S1 stops, and no answers were generated. The default search is unchanged.
- **Operational note:** Ollama reuses a model already loaded on the CPU, even when the next call allows the GPU. Unload the search model before building an index, or it runs on the CPU.
- **Next (owner decision):** a perfect-search test on the 98 records where search misses a labelled slide (search-improvement-design.md §4a). S2 (12 slides) is on hold until it is read.

## 2026-12-23 — App: boxes for background, earlier parts and figure details

- **Why:** the evaluation gives the model each question's background, earlier parts and figure details, but the app had one text box, so students could easily leave them out.
- **Change:** three optional boxes, joined by `application/question_input.py` in the evaluation layout (a test keeps the two identical). There is one length limit of 4,000 characters for all boxes, and a reminder when a numbered figure or table is named without details.
- **Checks:** 469 tests pass and Ruff is clean. The page was viewed with a stand-in answerer. Tried later the same day with the real model on three questions (see the perfect-search entry).
- **Effect on scores:** none expected; the evaluation already supplied this text.

## 2026-12-23 — Tidy-up of documents and answer code

- **Code removed:** four answer-side experiments that were measured and not adopted: query expansion, the calculator tool (with prompt `answer-0.6`), the cut-off rescue (E1) and the retry after a refusal. The last commit with them is `186e05d`. Their configs stay as records, and running one now stops with a message naming that commit.
- **Kept:** the search experiments, until the perfect-search test is read; all other prompts.
- **Behaviour unchanged:** with the default config, the old and new code sent the same 36 model requests and returned the same 18 answers and live display in a side-by-side test with canned model replies. 458 tests pass (fewer than before because the removed code's tests went with it).
- **Documents:** new guide `docs/README.md`; stale "draft" and "phase" status lines corrected; system-architecture.md now describes the system as built; README's "What didn't work" and "What's next" updated.

## 2026-12-23 — Perfect-search test: +10.7 points, between the two limits

- **Runs:** `route-1.3-pc`, cold, 98 development records where search misses a labelled slide, once with today's search and once with the labelled slides first. About 4 h 15 min, Ollama 0.40.25 throughout. `--oracle-context` now also works with the two-route config.
- **Result (Claude's reading):** 47.4% with today's search, 58.2% with perfect search, a gain of 10.7 points (95% interval +3.6 to +17.9). That is at most 4.7 points over all of development. Cut-offs rose from 6 to 9.
- **Reading fixed before the run:** 5 to 15 points means the owner decides. Debatable marks do not change this (+7.7 to +12.2). Details: search-improvement-design.md §4a.
- **Live check of the question boxes:** three development questions through the app page and the real model, no errors. With the table typed in, the CFS question was answered correctly; without it, the reminder appeared and the answer was wrong. The fragmentation question, with its earlier part filled in, gave the right count.
- **Checks:** 458 tests pass and Ruff is clean with the tidy-up applied to the main folder.
- **Decision (owner):** stop work on search; S2 (12 slides) is not run. Next: remove the unused search experiments from the code.

## 2026-12-23 — Unused search experiments removed

- **Removed** (owner decision, after search work stopped): hybrid search, the reranker, context sentences (with `scripts/enrich_chunks.py`), query rewriting, the course glossary and fusion with the page ranking. The last commit with them is `63c6189`. Their configs stay as records and are refused with a message naming that commit.
- **Kept:** parent-child search (the default), plain dense search (used inside it and by older configs) and the BM25 baseline (tests use it without a model). Private data files, including the glossary and the context sentences, were not touched.
- **Setup:** the `rerank` install extra is gone, because only the reranker used it. No installed package changes: docling brings in torch and transformers anyway.
- **Behaviour unchanged:** on 223 development questions the search returns the same slides in the same order as before (run `20261223-191846` against `20261223-140613`), and the default answer path sends identical model requests in the canned-reply test. 431 tests pass (fewer because the removed code's tests went with it).

## 2026-12-23 — Owner's blind marks compared (round-2026-12-15)

- **Result:** 24 answers, exact agreement 75% (18/24), kappa 0.66, below the 80% target. The earlier rounds gave 79% and 83%.
- **Same average:** both readers give 45.8% on these answers (owner C 6, P 10, W 4, X 4; Claude C 8, P 6, W 6, X 4). The owner uses P more often, in both directions.
- **Six disagreements:** all one step apart. Three are Claude W and owner P (two 7-state answers that list a whole trace containing the right step, and one half-right explanation). Two are Claude C and owner P. One is Claude P and owner W.
- **No reported score changes.** The owner's marks are a second reading, not ground truth. Giving P to traces that contain the right step would move the perfect-search gain by about half a point, so its reading stands.
- **Marking rule (owner, 2026-12-23), for new runs only:** when a question asks for one step and the answer lists a longer sequence, the mark is P if the right step is in the list. It replaces scoring such answers on their final transition. Existing scores stay as they are, so when a new run is compared with an old one, mark both under the same rule.

## 2026-12-27 — Student app redesign

- **Why:** the page looked like a developer tool, and an answer disappeared as soon as anything else on the page was used.
- **Changed:** light and dark theme, subject buttons, example questions, a sidebar with this session's questions, progress with a Stop button, readable slide names, copy and save, thumbs up or down with a note (private, next to the traces), and a Windows launcher. Details: setup-and-deployment.md §4.
- **Unchanged:** models, prompts, search and the default config, so the reported scores still apply. The safety rules also stay: no HTML, links and images in answers shown as text, reasoning never shown, plain error messages.
- **Checked:** unit tests cover answers staying on the page, reopening, examples, ratings and citation labels. In a real browser with the real model: all six examples, Stop, reopening, a rating, light, dark and phone width. A copy of the launcher was tested on another port with the browser opening replaced by a message.

## 2026-12-27 — The app becomes a chat

- **Owner feedback:** asked questions could not be changed or removed, and Copy and Save were not useful.
- **Changed:** a simple chat page. Chats are saved on this computer and can be reopened, renamed and deleted; questions can be edited, tried again after a stop or failure, and deleted. Copy and Save are removed. Details: setup-and-deployment.md §4.
- **Not included:** memory between questions. Each question is still answered on its own, as evaluated, and the page says so. Follow-up questions would change what the search and model receive, so they need their own design and measurement.
- **Unchanged:** models, prompts, search and default config.
- **Checked:** unit tests for the saved files and for each action; live in a real browser with the real model: asking, several questions in one chat, stopping, reopening, the edit form, the menu, and the page following new answers. Live checks found and fixed a message box that stayed locked after Streamlit's own Stop, old examples showing under a running answer, and the page not scrolling to new answers.

## 2026-12-27 — Plan for a web front end

- **Owner decision:** after trying a clickable mockup, replace the Streamlit page with a web front end.
- **Written:** [web-frontend-plan.md](../design/web-frontend-plan.md) and ADR-0007. Both approved the same day, with the new packages. Streamlit is removed only after the owner accepts the new app.

## 2026-12-27 — New web app built, ready for the owner's trial

- **Built:** plan steps 1 to 4: a local API (`src/ai_answerme/api`), the page (`web/`), a second launcher on port 8502, and a CI job for the page. The Streamlit app is unchanged and still starts on 8501.
- **New for the student:** undo after deleting, chats searched and grouped by date, sources in a side panel, formulas, tables and code set properly, and answers that carry on when the page is reloaded or another chat is opened.
- **Unchanged:** models, prompts, search and default config. The canned-reply test sends identical model requests.
- **Checked:** Python and page tests; live in Edge with the real model, in light, dark and phone width. The live checks found and fixed a crash when an edit was cancelled, which the page tests had missed because their stand-in browser behaved differently from Edge.
- **Next:** the owner tries it. Step 5 (move to port 8501, remove Streamlit) only after that.

## 2026-12-27 — The web app replaces Streamlit

- **Owner decision:** accepted after trying it. It now runs on port 8501 from `Start AI-ANSWERME.bat`. Streamlit, its settings, its tests and the packages only it used are removed. The last commit with it is `54addc9`.
- **Sources panel tidied (owner request):** each slide is a card with its title that opens and closes, and its text is laid out as bullets with levels, tables, commands, lecturer's notes and text read from figures. Saved chats benefit too, because only the display changed.
- **Words unchanged:** a check over all 2,187 slide texts found the same words in the same order, apart from a page number at the end, which is left out.
- **Unchanged:** models, prompts, search and default config; the canned-reply test sends identical model requests.

## 2026-12-27 — Version 1.0 and backup

- **Tagged:** `v1.0` at `ea8821e`, after the owner called this the best version of the project. Next: the owner uses it for study and rates answers, and the ratings decide what to improve.
- **Backup:** made to OneDrive (902 files, every file checked against its hash).
- **Fixed:** the backup script left out saved chats and ratings. They are now included by default, with a test.

## 2026-12-29 — Repository prepared for readers

- **README:** new screenshots of the web app (sample answer, made-up notes), a short summary, what the app does, a worked example, four problems and their fixes, and how the project was built. The install command named an extra that no longer exists (`ui`); it is now `app`.
- **Exam wording removed from the public config:** the exclusion reasons quoted exam questions. They now give only the kind of repeat and the record repeated. The excluded records, splits and papers are unchanged, and the full reasons are kept privately.
