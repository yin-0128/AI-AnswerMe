# Setup and Deployment

**Last updated:** 2026-12-10 · Target: single Windows 11 machine (see [problem-statement.md](../architecture/problem-statement.md))

Install things **when the phase needs them**, not all at once. Each Python package is added to `pyproject.toml` in the phase that first uses it.

## 1. Required now

| Tool | Status (2026-12-06) | Purpose |
|---|---|---|
| Python 3.12+ | Installed (3.12.10, 2026-12-10; 3.10.11 before) | Everything. The old 3.10 venv is kept as `.venv-py310` (ignored by Git and Ruff) until the owner deletes it |
| Git | Installed (2.53) | Version control |
| GitHub CLI `gh` | Installed (2.93), logged in as `yin-0128` | Run `gh auth setup-git` once so `git push` uses this login (otherwise the Windows credential manager asks to sign in) |
| Project venv | Created (`.venv`) | `py -3.12 -m venv .venv` → `.venv\Scripts\activate` → the CUDA PyTorch step in §2 → `pip install -c constraints.txt -e .[dev,ui,rerank,bench]`. `constraints.txt` holds the exact versions of the working environment; without it pip picks the newest docling/rapidocr, which parse the notes differently from the stored corpus (see the note below this table) |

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
| 4 Generation | Ollama (installed, 0.30.11) plus an answer model, e.g. a Qwen3 8B 4-bit tag via `ollama pull …` | Check the exact model tags at install time; record them in the experiment config |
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

```bash
pip install -e .[ui]
streamlit run src/ai_answerme/ui/streamlit_app.py --server.address 127.0.0.1
# another generation config, e.g. the fast route only:
streamlit run src/ai_answerme/ui/streamlit_app.py --server.address 127.0.0.1 -- --config configs/generation-fast.json
# or: set AI_ANSWERME_GENERATION_CONFIG=configs/generation-fast.json
```

- **Config:** `--config`, else `AI_ANSWERME_GENERATION_CONFIG`, else `configs/generation.json`. The page shows the config version in use.
  - The default is `route-1.1`: the routing config `route-1.0` (same settings as `route-0.2`, adopted 2026-12-10 after the validation run, [generation-design.md](../design/generation-design.md) §3f) plus the abstention check `check-0.2` (§3g), adopted the same day.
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

## 5. Deployment (MVP)

Local only: run the app bound to `127.0.0.1`. Any network or multi-user exposure first requires the changes listed in [threat-model.md](../security/threat-model.md).
