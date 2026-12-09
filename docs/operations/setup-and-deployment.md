# Setup and Deployment

**Last updated:** 2026-12-10 · Target: single Windows 11 machine (see [problem-statement.md](../architecture/problem-statement.md))

Install things **when the phase needs them**, not all at once. Each Python package is added to `pyproject.toml` in the phase that first uses it.

## 1. Required now

| Tool | Status (2026-12-06) | Purpose |
|---|---|---|
| Python 3.10+ | Installed (3.10.11) | Everything |
| Git | Installed (2.53) | Version control |
| GitHub CLI `gh` | Installed (2.93), logged in as `yin-0128` | Run `gh auth setup-git` once so `git push` uses this login (otherwise the Windows credential manager asks to sign in) |
| Project venv | Created (`.venv`) | `python -m venv .venv` → `.venv\Scripts\activate` → `pip install -e .[dev]`, then the CUDA PyTorch step in §2 |

## 2. By phase

| Phase | Install | Notes |
|---|---|---|
| 1 Evaluation data | `python-docx`, `pydantic` (pip); Microsoft Word; optional diagrams.net (draw.io) desktop | Word is the authoring tool |
| 2 Ingestion | `docling`, `python-pptx` (installed via `pip install -e .[dev]`); `pymupdf` only for benchmarks (`.[bench]`) | **GPU (installed 2026-12-07):** replace the CPU PyTorch with the CUDA build, about 7.5× faster for Docling (ADR-0006): `pip install --force-reinstall --no-deps "torch==2.14.1+cu130" "torchvision==0.29.1+cu130" --index-url https://download.pytorch.org/whl/cu130`. Check with `python -c "import torch; print(torch.cuda.is_available())"`. A plain `pip install` may put the CPU build back; re-run this if so. |
| 3 Retrieval | No new Python package (BM25 in-house, numpy exact search, no vector database per ADR-0005). Ollama with `ollama pull qwen3-embedding:0.6b`; use `http://127.0.0.1:11434` | Done 2026-12-07 |
| 4 Generation | Ollama (installed, 0.30.11) plus an answer model, e.g. a Qwen3 8B 4-bit tag via `ollama pull …` | Check the exact model tags at install time; record them in the experiment config |
| 5 UI/API | `pip install -e .[ui]` (streamlit 1.65.0, pinned); later `fastapi`, `uvicorn` | Installed 2026-12-10; see §4 |
| 6 Hardening | `pip-audit`; optional Docker Desktop | CI via GitHub Actions |

## 3. Backup

Private data (`data/raw`, `data/evaluation`, `data/assets`) is not in Git, so back it up separately:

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
# another generation config, e.g. the routed working config:
streamlit run src/ai_answerme/ui/streamlit_app.py --server.address 127.0.0.1 -- --config configs/experiments/route-0.2.json
# or: set AI_ANSWERME_GENERATION_CONFIG=configs/experiments/route-0.2.json
```

- **Config:** `--config`, else `AI_ANSWERME_GENERATION_CONFIG`, else `configs/generation.json`. The page shows the config version in use.
- **First load:** reads the documents and the embedding index once. Streamlit caches them for all sessions.
- **Errors:** if Ollama is unreachable, the page shows a plain message. The full trace goes to the console log.
- **Speed:** fast-route answers take about 5–20 s. Worked-route answers (routing configs) use a 16k context:
  - Ollama started with `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`: a median of about 80 s.
  - Without them, the model spills to the CPU: one test took 371 s (2026-12-10).
  - Setting them permanently is an owner decision, pending the validation run.

## 5. Deployment (MVP)

Local only: run the app bound to `127.0.0.1`. Any network or multi-user exposure first requires the changes listed in [threat-model.md](../security/threat-model.md).
