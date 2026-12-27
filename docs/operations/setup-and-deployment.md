# Setup and Deployment

**Last updated:** 2026-12-11 · Target: single Windows 11 machine (see [problem-statement.md](../architecture/problem-statement.md))

Install things **when the phase needs them**, not all at once. Each Python package is added to `pyproject.toml` in the phase that first uses it.

## 1. Required now

| Tool | Status (checked 2026-12-11) | Purpose |
|---|---|---|
| Python 3.12+ | Installed (3.12.10, 2026-12-10; 3.10.11 before) | Everything. The old 3.10 venv (`.venv-py310`) was deleted on 2026-12-12 |
| Git | Installed (2.53) | Version control |
| GitHub CLI `gh` | Installed (2.93), logged in as `yin-0128` | Run `gh auth setup-git` once so `git push` uses this login (otherwise the Windows credential manager asks to sign in) |
| Project venv | Created (`.venv`) | `py -3.12 -m venv .venv` → `.venv\Scripts\activate` → the CUDA PyTorch step in §2 → `pip install -c constraints.txt -e .[dev,ui,bench]`. `constraints.txt` holds the exact versions of the working environment; without it pip picks the newest docling/rapidocr, which parse the notes differently from the stored corpus (see the note below this table) |

**Parser versions are part of the corpus.** The stored corpus was parsed with `docling` 2.156.0 and `rapidocr` 3.10.0. A fresh install without `constraints.txt` on 2026-12-10 pulled `docling` 2.157.0 and `rapidocr` 3.10.1. Re-parsing with them changed all 41 lecture-note files:
- OCR text on 30 slides;
- figure positions on every TCP/IP file;
- the element count of some files (tcpip_notes_07: 311 → 295).

Upgrading a parser is therefore its own change. It needs a re-ingest, new retrieval and generation baselines, and owner approval. Regenerate `constraints.txt` (`pip freeze --exclude-editable`, without torch/torchvision) only together with such a change or a security fix.

## 2. By phase

| Phase | Install | Notes |
|---|---|---|
| 1 Evaluation data | `python-docx`, `pydantic` (pip); Microsoft Word; optional diagrams.net (draw.io) desktop | Word is the authoring tool |
| 2 Ingestion | `docling`, `python-pptx` (installed via `pip install -e .[dev]`); `pymupdf` only for benchmarks (`.[bench]`) | **GPU (installed 2026-12-07):** replace the CPU PyTorch with the CUDA build, about 7.5× faster for Docling (ADR-0006): `pip install --force-reinstall --no-deps "torch==2.14.1+cu130" "torchvision==0.29.1+cu130" --index-url https://download.pytorch.org/whl/cu130`. Check with `python -c "import torch; print(torch.cuda.is_available())"`. A plain `pip install` may put the CPU build back; re-run this if so. |
| 3 Retrieval | No new Python package (BM25 in-house, numpy exact search, no vector database per ADR-0005). Ollama with `ollama pull qwen3-embedding:0.6b`; use `http://127.0.0.1:11434` | Done 2026-12-07 |
| 4 Generation | Ollama 0.40.21 (0.30.11 until 2026-12-09) plus `ollama pull qwen3:8b` (Q4_K_M, digest `500a1f067a9f`) | Record the exact model tag and digest in the experiment config; a different Ollama version changes results slightly, so baselines name it |
| 5 UI/API | `pip install -e .[ui]` (streamlit 1.68.0, pinned; 1.65.0 until 2026-12-10, which capped pillow below the fixed 13.0); later `fastapi`, `uvicorn` | Installed 2026-12-10; see §4 |
| 6 Hardening | `pip-audit` (in the `dev` extra); optional Docker Desktop | CI via GitHub Actions (`.github/workflows/ci.yml`), added 2026-12-10; see development-workflow.md |

## 3. Backup

Private data (`data/raw`, `data/evaluation`, `data/assets`) and `reports/` (scored runs and the owner's calibration scores, which cannot be regenerated; included since 2026-12-10) are not in Git, so back them up separately:

```bash
python scripts/backup_data.py --dest "C:/Users/User/OneDrive/AI-AnswerMe-backups"
# or set BACKUP_DIR in .env / environment and run: python scripts/backup_data.py
```

- Creates `ai-answerme-data-<timestamp>.zip` with a `MANIFEST.json` of SHA-256 hashes, verifies the archive, and keeps the newest 5 (`--keep N`).
- The destination must be outside the project folder.
- Run it after each labelling or authoring session.
- First backup: 2026-12-06, to OneDrive (58.4 MiB, 137 files). OneDrive is the only off-disk option on this machine. Confirm in the OneDrive app that the folder is syncing.

## 4. Running the student app

Needs Ollama running (`http://127.0.0.1:11434`) with the answer model pulled, and the processed corpus and indexes in `data/processed/` and `data/indexes/`.

**On Windows:** double-click `Start AI-ANSWERME.bat` in the project folder. It checks that Ollama is running, starts the app and opens the browser. To stop the app, press **Close app** in the sidebar or close the window.

Otherwise, start it **from the project root**, so Streamlit reads `.streamlit/config.toml`, then open http://127.0.0.1:8501:

```bash
pip install -e .[ui]
streamlit run src/ai_answerme/ui/streamlit_app.py
# another generation config, e.g. the fast route only:
streamlit run src/ai_answerme/ui/streamlit_app.py -- --config configs/generation-fast.json
# or: set AI_ANSWERME_GENERATION_CONFIG=configs/generation-fast.json
# without per-question traces:
streamlit run src/ai_answerme/ui/streamlit_app.py -- --no-trace
```

- **Page** (a chat since 2026-12-27):
  - Type a question at the bottom and press Enter. The buttons above the box choose the subject. The example questions are general topics from the notes, not exam questions.
  - **Each question is answered on its own.** The model does not see the other questions in the chat, because that is how the system was evaluated. A follow-up such as "explain more" needs the topic written out.
  - Under each answer: the slides it cites, how it was answered, and thumbs up or down.
  - **Edit** changes a question and answers it again; the old answer is replaced. **Delete** removes one question. Other questions in the chat are unaffected.
  - The **…** menu beside a chat renames or deletes it.
  - **Stop** ends an answer that takes too long, and so does using another button. The question stays, with **Try again**. That button appears only for stopped or failed questions, because the default settings give the same answer to the same question.
  - **Close app** ends the program for every open tab. Ctrl+C usually works too, but Streamlit then waits for open browser connections without a time limit and can hang (seen 2026-12-27). If that happens, close the terminal window.
  - The look is set in `[theme]` in `.streamlit/config.toml` and follows the computer's light or dark setting. It uses built-in fonts only, so nothing is fetched from outside.

- **Saved chats** (`storage/chats.py`):
  - One file per chat in `data/chats/` (gitignored and private: answers and the slide text behind them are in it). Use `-- --chat-dir <folder>` to move the files and `-- --no-chats` to save nothing.
  - Deleting a chat or question deletes it there only. The trace of the question in `data/traces/` stays, and the delete box says so.

- **Ratings:** thumbs up or down, with an optional note, is appended to `feedback.jsonl` in the trace folder. The last line for a trace ID counts. It is not offered with `--no-trace`.

- **Question boxes** (added 2026-12-23, `application/question_input.py`):
  - **Add details** beside the subject buttons holds three optional boxes, **Background**, **Earlier parts** and **Figure or table details**, and the marks. The app cannot see the exam paper or any picture.
  - They are joined in the same layout as the evaluation questions. As in the default config, earlier parts go to the answer model but not to the search.
  - All boxes together may hold 4,000 characters.
  - If the question names a numbered figure or table and its box is empty, the page shows a reminder and still answers.

- **Traces** (added 2026-12-13, `observability/tracing.py`):
  - Each question, or failure, is appended to `data/traces/<date>.jsonl` (gitignored). The record holds the question and answer text, the retrieved chunk IDs and scores, the citations, route, versions, timings and tokens.
  - It never holds slide text, reasoning or tracebacks.
  - The same record is shown under each answer in the collapsed **How this was answered** panel, with its trace ID.
  - Use `-- --trace-dir <folder>` to move the files and `-- --no-trace` to turn tracing off. The files are private, like `reports/`; delete them when they are no longer needed.

- **`.streamlit/config.toml`** (added 2026-12-11, threat-model.md §1, T12):
  - binds to `127.0.0.1:8501`. Without it, Streamlit listens on every network interface unless `--server.address` is given each time;
  - turns off Streamlit's usage statistics;
  - runs headless (no browser auto-open and no first-run e-mail prompt);
  - hides developer tools and error details from students;
  - disables file-watch reruns, and sets the upload limit to 1 MB (the app takes no uploads).
  - `tests/unit/test_streamlit_config.py` checks these settings and that each one is a real Streamlit option.
  - Started from another folder, Streamlit would not read the file: always start from the project root.

- **Config:** `--config`, else `AI_ANSWERME_GENERATION_CONFIG`, else `configs/generation.json`. The page shows the config version in use.
  - The default since 2026-12-14 is `route-1.3-pc`: `route-1.1` with parent-child retrieval `retrieval-0.12-parent-child` on both routes ([retrieval-design.md](../design/retrieval-design.md) §5i; confirmed on validation 2026-12-14). Its fast route is `configs/experiments/gen-0.20-pc.json` and its worked route `configs/experiments/gen-0.21-think-long-pc.json`. The first question after a fresh start embeds the 3,147 child chunks once if their cache is missing (about 100 s on the GPU).
  - The previous default was `route-1.1`: the routing config `route-1.0` (same settings as `route-0.2`, adopted 2026-12-10 after the validation run, [generation-design.md](../design/generation-design.md) §3f) plus the abstention check `check-0.2` (§3g), adopted the same day.
  - The check adds about 1.5 s per question. When the notes do not mention the question's topic, the app says so instead of answering.
  - The fast-only config `configs/generation-fast.json` has no abstention check.
  - Its fast route is `configs/generation-fast.json` (`gen-0.6`).
- **First load:** reads the documents and the embedding index once. Streamlit caches them for all sessions.
- **Errors:** if Ollama is unreachable, the page shows a plain message. The full trace goes to the console log.
- **Speed:** fast-route answers take about 5–20 s; worked-route answers a median of about 75 s, up to about 5 min.
  - The worked route uses a 16k context, which fits on the 8 GB GPU only with `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`. Without them the model spills to the CPU: one test took 371 s.
  - These two are set as **Windows user environment variables** (owner decision 2026-12-10), so the Ollama desktop app and `ollama serve` both use them.
  - Ollama reads them only at start, so quit and restart Ollama after changing them.
  - A terminal or editor opened before the variables were set does not have them, and neither does an `ollama serve` started from it. Check the server log's `server config` line for `OLLAMA_FLASH_ATTENTION:true OLLAMA_KV_CACHE_TYPE:q8_0`.
  - **They also change retrieval results slightly.** Flash attention changes the query embeddings' rounding. On the validation split, MRR is 0.630 with it and 0.606 without it (12 of 82 records move a rank or two). All retrieval baselines were measured with it on, so run experiments with these settings.
  - To undo: delete both variables (System Properties → Environment Variables), then restart Ollama.

### New student app (trial)

The new web page (ADR-0007) runs beside the old app until it is accepted. Both read the same saved chats, so use one at a time.

1. Install once: `pip install -c constraints.txt -e .[dev,app,ui]`, and [Node.js](https://nodejs.org) 22 or newer.
2. Double-click `Start AI-ANSWERME (new).bat`, or run `python -m ai_answerme.api --open`. It opens http://127.0.0.1:8502.
3. To stop it, choose **Settings**, then **Close app**, or close the window.

- **Building the page:** the first start, and the first after an update of `web/`, builds the page. The very first also downloads its packages from npm. After that nothing is fetched from outside.
- **Options:** `--config`, `--port`, `--chat-dir`, `--no-chats`, `--trace-dir` and `--no-trace`.
- **Deleting:** a deleted chat or question can be brought back for 6 seconds. If the page is closed in that time, nothing is deleted.
- **Closing or reloading the page** does not stop an answer. It is finished and saved.
- **Working on the page:** in `web/`, `npm run dev` with the app running on port 8502; `npm test` and `npm run build` for the checks.

## 5. Deployment (MVP)

Local only: run the app bound to `127.0.0.1`. Any network or multi-user exposure first requires the changes listed in [threat-model.md](../security/threat-model.md).

## 6. Setting up on a new machine (runbook)

These steps rebuild a working app from an empty machine. The private course files come from the owner's backup (§3), never from Git.

1. **Hardware:** Windows 11 and an NVIDIA GPU with at least 8 GB (measured peak 7.1 GB, §7).
   - RAM: tested with 32 GB. The measured use is about 2.5 GB beyond Windows and the browser, so 16 GB should be enough (not tested).
   - Disk: about 12 GB free (models 5.8 GB, the Python environment with CUDA PyTorch 4.0 GB, data under 1 GB).
2. **Tools:** Python 3.12, Git and Ollama (§1–§2).
   - Set the user environment variables `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`, then restart Ollama (§4).
3. **Models:** `ollama pull qwen3:8b` and `ollama pull qwen3-embedding:0.6b`.
   - Check the digests: `ollama list` shows `500a1f067a9f` and `ac6da0dfba84`.
4. **Code:** `git clone https://github.com/yin-0128/AI-AnswerMe.git`, then:
   - `py -3.12 -m venv .venv`;
   - the CUDA PyTorch step (§2, Phase 2);
   - `pip install -c constraints.txt -e ".[dev,ui]"`.
   - Check: `ruff check .` and `pytest` pass (they need no course files and no Ollama).
   - **Do the CUDA PyTorch step before the `pip install`.** `constraints.txt` pins torch 2.14.1 and torchvision 0.29.1 (since 2026-12-12), so without that step pip installs the 2.14.1 CPU build, not the CUDA one; the app then answers, but ingestion OCR runs on the CPU. Before the pin, the clean-install check of 2026-12-11 got torch 2.15.0. A different torch has not been compared with the stored corpus, so treat it like a parser change (§1).
   - **Verified 2026-12-11** on this machine: a fresh clone of commit `088960d` in a new Python 3.12 environment, with the CPU torch.
     - Installed in 4 min 46 s.
     - Ruff clean, 325 tests pass.
     - `pip-audit`: no known vulnerabilities.
5. **Course files:** unzip the latest backup into the project root. It restores `data/raw`, `data/evaluation`, `data/assets` and `reports/`. Check `MANIFEST.json`.
6. **Ingest:** `python scripts/ingest_corpus.py`.
   - Writes `data/processed/` and an ingestion report.
   - Exit code 0 means every file parsed.
   - The corpus version in `data/processed/corpus_manifest.json` should be `b34c34a1e4e3`; anything else means a parser version differs (§1).
7. **Search index:** built automatically on the first question (embeddings cached in `data/indexes/`, 27 MB). Or run `python scripts/eval_retrieval.py`, which also checks search quality: development MRR 0.648 on dataset v0.8 (retrieval-design.md §5h).
8. **Run:** start the app (§4) and ask one question per subject.
9. **Back up** after any new labelling (§3).

## 7. Resources and speed (measured 2026-12-11)

`python scripts/benchmarks/app_resources.py` goes through the app's answer path with five fixed questions written for the benchmark (not from any evaluation split), then two at the same time. It writes `reports/benchmarks/<time>-app-resources.json`.

Environment: NVIDIA GeForce RTX 4060 (8 GB, driver 617.42), AMD Ryzen 5 5600G, 32 GB RAM, Windows 11, Python 3.12.10, Ollama 0.40.21, qwen3:8b Q4_K_M, config `route-1.1`. One run; the answers were identical to an earlier run.

| Measure | Result |
|---|---|
| App start (documents and cached index) | 0.3 s |
| First question after the model was unloaded | 12.6 s (about 6.5 s of it is loading the model) |
| Fast route, model loaded | 2.9–5.9 s (search about 0.1–1 s, abstention check about 1–1.4 s, then 45 tokens/s) |
| Worked route (round-robin calculation) | 145 s: 129 s of thinking before the first visible token, 5,775 tokens |
| Off-syllabus question (declined by the check) | 6.3 s |
| Two fast questions at the same time | 10.7 s and 14.3 s. Ollama answers one at a time, so the second waits for the first |
| GPU memory peak | 7.1 of 8 GB (about 1.0 GB is used by Windows and other apps) |
| Ollama RAM (server and model runners) | 2.4 GB |
| Answer pipeline RAM, without Streamlit | 95 MB |

- **One machine, one student at a time.** Questions are answered in turn. A worked question holds up everyone behind it for 1–5 minutes, so the MVP suits one student at a time on one machine. Several students would need a queue, a second GPU or a hosted model: an architecture decision, not a setting.
- Speeds from the evaluation runs agree: fast p50 about 5–6 s, worked p50 about 55–75 s, maximum about 290 s (generation-design.md §3h).

## 8. Known limitations (for students and reviewers)

- **Accuracy (pilot-sized, Claude's reading, confirmed by the owner's blind sample):**
  - 55% on the held-out test papers: 29 correct and 28 partly correct of 78.
  - Explanation and comparison questions are mostly right. Calculations (35%) and diagrams (50%) are often only partly right.
  - **Answers are a study aid, not a marking scheme.** Check them against the cited slides.
- **Subjects:**
  - TCP/IP is the weakest (43%), mainly because search misses relevant slides (retrieval-design.md §5e–5g).
  - OOSAD is the strongest (75%).
- **Declining:**
  - The app declines when the notes don't cover a question: 5 of 6 test probes, 39 of 44 on development and validation.
  - It sometimes also declines questions whose data is in the question itself (6 of 78 on test).
- **Diagrams** are described in text only; the app draws no figures.
- **Speed:** worked problems take 1–5 minutes (§7). Since 2026-12-13 the app shows the answer as it is written. On the worked route, a "Working through the problem…" note is shown first, because the model's reasoning, which takes most of the time, is not shown. The checked final answer then replaces the live text.
- **Scope:** only the three pilot subjects' lecture notes. No textbooks, web or answer schemes (CLAUDE.md §2).
