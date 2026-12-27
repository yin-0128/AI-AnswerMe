# Fix Log

Record reproducible issues, symptoms, root cause, fix, tests added, and verification results.

## 2026-12-06 — `.gitkeep` placeholders in ignored data directories could not be tracked

- **Symptom:** `data/processed/.gitkeep` and `data/indexes/.gitkeep` would never be committed, so a fresh clone would lack those folders.
- **Root Cause:** `.gitignore` ignored whole directories (`data/processed/`, `data/indexes/`). Git cannot re-include a file inside an ignored directory. Separately, `data/evaluation/` (exam-derived, private) was not ignored at all.
- **Fix:** Changed to `data/processed/*`, `data/indexes/*` and `data/evaluation/*`, each with a `!…/.gitkeep` exception. Removed the stale `raw_notes/` and `raw_transcriptions/` entries.
- **Tests Added:** None (configuration). Verified manually, as below.
- **Verification:** `git add -A --dry-run` lists all three `.gitkeep` files and no raw or private files. `git check-ignore` confirms `data/raw/…pptx`, `data/processed/x.json`, `data/evaluation/x.jsonl`, `.env` and `reports/r.json` are ignored.

## 2026-12-06 — Pydantic could not evaluate `date | None` in `Verification`

- **Symptom:** Test collection failed with `TypeError: Unable to evaluate type annotation 'date | None'`.
- **Root Cause:** The field named `date` shadowed the imported `datetime.date` type inside the class namespace when Pydantic resolved the postponed annotation.
- **Fix:** Import the type as `Date` (`from datetime import date as Date`) and annotate `date: Date | None`. The field name stays `date`, as the schema requires.
- **Tests Added:** Covered by `test_verified_requires_answer_reviewer_and_date` (model and converter level).
- **Verification:** Full suite passes (38 tests).

## 2026-12-07 — Normalisation removed bullet indentation

- **Symptom:** Nested PPTX bullets lost their level; sub-points merged with parent points.
- **Root Cause:** `normalise_text` collapsed all runs of spaces, including the leading indentation that encodes the bullet level.
- **Fix:** Collapse only inner whitespace; keep leading indentation (tabs become two spaces).
- **Tests Added:** indentation case in `tests/unit/test_ingestion.py`.
- **Verification:** Full suite passes; levels visible in processed OS/OOSAD documents.

## 2026-12-07 — Slide content hidden or polluted on real decks (pptx-0.1 → 0.3)

- **Symptom:** Inspection of the first full run showed: (1) OS decks 06, 09, 10 had no titles (blank layouts with text-box titles), so their slides inherited wrong headings; (2) slide-number text boxes were indexed as content; (3) alt text such as "Picture 2" (×33), "Screen Clipping", file names, a Windows temp path and Office auto-captions ("Description generated with very high confidence") made picture-only slides look like they had text.
- **Root Cause:** The extractor trusted only title placeholders and took any non-empty alt text as a description.
- **Fix:** Infer the title from the topmost single-line text box in the top 15% (flag `title_inferred`; compare by `shape_id`, because python-pptx returns new proxy objects); skip text boxes equal to the slide number; accept alt text only if it is ≥ 3 words and not a default name, file name, path or machine caption. Raw alt text stays in `raw_text`. Format version bumped to pptx-0.2, then pptx-0.3.
- **Tests Added:** slide-4 fixture (blank layout, text-box title, slide-number box, default alt text) and parametrised `test_meaningful_alt_text` cases.
- **Verification:** 147 inferred titles checked; 5 remaining alt texts are real descriptions.

## 2026-12-07 — Corpus version ignored format-specific versions

- **Symptom:** After the pptx-0.3 bump, the corpus version would not change, although PPTX documents had.
- **Root Cause:** The corpus hash used the global `config_version` only, not each file's `config_version/<format version>` cache key.
- **Fix:** Hash each file's own cache key.
- **Tests Added:** `test_format_version_bump_reparses_and_changes_corpus_version` (fails on the old key, passes with the fix).
- **Verification:** New corpus version `5c9e1a59c3de` after the pptx-0.3 run.

## 2026-12-07 — PDF chunks repeated their heading

- **Symptom:** TCP/IP chunks began with the heading twice (for example "UCCN2243: IP Subnet rule #7" on two lines), which doubled its BM25 weight.
- **Root Cause:** The chunker skipped only `title` elements that duplicate the heading prefix. Docling emits section headers as `heading` elements.
- **Fix:** Skip both `title` and `heading` elements when they equal the current heading.
- **Tests Added:** `test_pdf_heading_element_not_repeated_after_prefix` (fails on the old code, passes with the fix).
- **Verification:** Full suite passes. The smoke-run report made with the buggy chunks was deleted, and the baseline was recorded after the fix. TCP/IP Hit@5 fell from 0.50 to 0.25: the duplicate heading had been helping one record by chance.

## 2026-12-07 — Each Ollama request took ~2.3 s through `localhost`

- **Symptom:** Dense queries took 2.2 s each (p50), and indexing 2,094 chunks took 220 s. The time was the same for 1 text or 32 texts per request.
- **Root Cause:** On this Windows machine `localhost` resolves to IPv6 `::1` first. Ollama listens on IPv4 `127.0.0.1`, so every new connection waited about 2.2 s before falling back.
- **Fix:** The default and configured base URL is now `http://127.0.0.1:11434`.
- **Tests Added:** None automated, since this is environment-specific. It is documented in ADR-0004 and retrieval-design.md.
- **Verification:**
  - Measured 2,327 ms through `localhost` vs 123 ms through `127.0.0.1` for one text.
  - Re-ran both experiments: rankings identical, query p50 136 ms, and a cold corpus embedding now takes 54 s.
  - The reports with wrong timing were replaced.

## 2026-12-07 — KEY POINTS numbering continued across questions in Word

- **Symptom:** In the authoring DOCX files, the second question's KEY POINTS displayed as 4, 5, 6... instead of 1, 2, 3 (reported by the owner).
- **Root Cause:** The template and the draft tool used the "List Number" style for every key point. In Word that is one list for the whole document, so the count never restarts. The converter already counted key points per question, so the JSONL was correct. But reviewers read the displayed numbers when filling `supports_points`, so a wrong number could be typed into the evidence table.
- **Fix:** `docx_numbering.restart_key_point_numbering` gives each question's KEY POINTS its own list that starts at 1. Only numbering properties change, and a second run changes nothing. The template generator and `fill_drafts` call it. `scripts/fix_key_point_numbering.py` repairs existing files after copying them to `data/evaluation/authoring/backups/`.
- **Tests Added:** `tests/unit/test_docx_numbering.py`. The template test failed before the template called the fix.
- **Verification:**
  - Ran the script on the 3 authoring originals and the 3 draft copies (34 lists).
  - The converter output (records, errors, warnings) was byte-identical before and after.
  - A second run reported every file as unchanged.

## 2026-12-07 — Reranker report crash and memory spike

- **Symptom:**
  - `scripts/eval_retrieval.py` with a `"rerank"` config raised `KeyError: 'k1'` after the evaluation had finished. The JSON report was written; the Markdown report was not.
  - The run also logged a CUDA out-of-memory warning for a 3.1 GB allocation.
- **Root Cause:**
  - `retrieval_eval._retriever_summary` knew only bm25, dense and hybrid, and fell through to the BM25 branch.
  - `Qwen3Reranker.score` asked the model for logits at every position (batch × sequence × 151k vocabulary), although only the last position is used.
- **Fix:**
  - Added a `rerank` case to the summary, naming the reranker model, the candidate count, the base retriever and any fusion.
  - The scorer now calls the model with `logits_to_keep=1`.
- **Tests Added:** `tests/unit/test_reranker.py::test_report_summary_names_reranker_and_base`, written first and failing with the `KeyError`.
- **Verification:**
  - The 8-slide check gives identical scores before and after the change (largest difference 0.0).
  - The re-run of `retrieval-0.6` reproduced the same metrics, with no OOM, and query p50 fell from 3.9 s to 1.8 s.

## 2026-12-09 — Answers changed between identical evaluation runs

- **Symptom:** 44 of 86 answers differed between two `route-0.1` runs with the same config, model, temperature 0 and seed 1. Thinking answers varied most, including which ones hit the output limit.
- **Root Cause:** Ollama reuses the KV cache of the shared prompt prefix from the previous request. Reused values differ slightly from freshly computed ones, so each answer depended on the question asked before it. Stopping the model with `ollama stop` between requests was not reliable: the unload sometimes finished after the next request had started.
- **Fix:** `--cold` mode in `scripts/eval_generation.py`. Every request is sent with `keep_alive: 0`, and `OllamaChat.unload()` unloads the generators before the run, so each question runs on a freshly loaded model. The report records cold mode and the `OLLAMA_*` server settings.
- **Tests Added:** `tests/unit/test_cold_model.py` (overrides merge without changing the config, keep_alive 0 is sent with each request, the unload request, the report marks cold runs).
- **Verification:** Repeated cold runs of the same questions gave byte-identical answers in fast and thinking mode. Cost: about 3.6 s of model load per question.

## 2026-12-10 — Embedding cache dropped vectors of other texts

- **Symptom:** an RRF of the plain and the enriched dense index (`retrieval-0.9`) took 40 minutes to index on every run, although both indexes had been built already.
- **Root Cause:** `embed_with_cache` rewrote the cache file with only the current call's texts. Plain and enriched chunk texts share one file (same model and chunking version), so building one index deleted the other's vectors.
- **Fix:** the file now keeps every known vector (`unique = sorted(known)`). Results were never affected, only time.
- **Tests Added:** `tests/unit/test_dense_retrieval.py::test_cache_keeps_vectors_of_other_text_sets`, which failed before the fix.
- **Verification:** 240 tests pass. The retrieval runs on 2026-12-09/10 used a separate cache folder (`data/indexes/ollama-0.40.21`); the default cache was not touched.

## 2026-12-10 — Student app showed a raw error when Ollama was down at startup

- **Symptom:** with Ollama stopped, the app page showed "Could not start the assistant: EmbeddingError: Ollama request to http://127.0.0.1:11434/api/tags failed: …" instead of the plain message.
- **Root Cause:** the search index checks Ollama for the embedding model while the app starts, before any question is asked. Only answering errors went through `describe_error`, and it recognised only `GenerationError`. The smoke tests used a fake answerer, so they never ran startup.
- **Fix:** `run_app` loads the answerer and shows startup failures through `describe_error`. `describe_error` treats `EmbeddingError` like `GenerationError` ("start Ollama, then reload"). The full trace still goes to the log.
- **Tests Added:**
  - `tests/unit/test_ui_presenter.py::test_describe_error_treats_embedding_failures_as_ollama_down`
  - `tests/unit/test_ui_app.py::test_startup_with_ollama_down_shows_plain_error`
  - Both failed before the fix.
- **Verification:** 256 tests pass. The real app file, run with Ollama stopped, shows only the plain message and no question box.

## 2026-12-10 — A refusal written without the marker counted as an answer

- **Symptom:** in the held-out test run, probe ABST-TCPIP-11 (HTTP/2) was counted as missed. The model had declined: "The question cannot be answered based on the provided excerpts. The excerpts do not mention HTTP/2…". The student app would show such a reply as an ordinary answer, with no "not enough evidence" notice.
- **Root Cause:** `citations.is_insufficient` recognised only the INSUFFICIENT EVIDENCE marker line, or a coverage of "none". The prompt asks for the marker, but the model sometimes refuses in plain words. The same miss was already in the stored development and validation probe runs (ABST-OOSAD-15, ABST-OOSAD-17, ABST-TCPIP-02) and went unnoticed.
- **Fix:** a reply also counts as a refusal when it cites no excerpt at all and its first paragraph contains refusal wording:
  - "cannot be answered";
  - "insufficient to answer";
  - "the excerpts / notes / material do not contain / mention / include / cover / discuss / explain / describe / provide".

  Answers that cite anything, or that note a gap and then answer ("not explicitly stated in the excerpts. However, …"), stay answers.
- **Tests Added:** `tests/unit/test_abstention_check.py`:
  - `test_unmarked_refusal_without_citations_counts_as_abstaining` (4 cases), which failed before the fix;
  - `test_answers_with_gap_notes_are_not_abstentions` (5 cases).
- **Verification:**
  - 309 tests pass; Ruff clean.
  - Old and new detector compared over all 1,286 stored development and validation answers (exam and probes). Exactly 5 change, all real refusals:
    - the 3 probes above, in the `route-1.0` probe runs;
    - one exam answer in two old, unscored `gen-0.1` runs.
  - No scored exam answer changes, so no reported exam score moves.
  - Adopted probe results (`route-1.1`) are unchanged.
  - `route-1.0` baseline probe counts would read 25/29 (was 24) on development and 12/15 (was 10) on validation.
  - **Test (diagnostic only, not a revised result):** of 84 stored test answers, only ABST-TCPIP-11 changes; no exam answer does. The reported test result stays 5 of 6 probes, as run under the frozen protocol.

## 2026-12-27 — The app could hang when stopped

- **Symptom:** after Ctrl+C the page was gone, but the program kept running and the terminal stayed busy.
- **Cause (from the hung process and the library code):** the port was closed and the main thread was still in the server loop. On shutdown, the server waits for open connections and tasks without a time limit, Streamlit has no setting for it, and a second Ctrl+C does not force it. Which connection was left open is not known: stopping while idle, after an answer and in the middle of an answer each took about 0.5 s in tests.
- **Fix:** a **Close app** button that ends the program directly, and the launcher now says how to stop.
- **Test:** `test_ui_app.py::test_close_app_says_goodbye_and_ends_the_program`, plus a live check with the launcher.

<!-- Template:
## YYYY-MM-DD — Short Issue Title
- **Symptom:**
- **Root Cause:**
- **Fix:**
- **Tests Added:**
- **Verification:**
-->
