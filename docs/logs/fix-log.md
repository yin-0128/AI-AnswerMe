# Fix Log

Record reproducible issues, symptoms, root cause, fix, tests added, and verification results.

## 2026-12-06 — `.gitkeep` placeholders in ignored data directories could not be tracked

- **Symptom:** `data/processed/.gitkeep` and `data/indexes/.gitkeep` would never be committed, so a fresh clone would lack those folders.
- **Root Cause:** `.gitignore` ignored whole directories (`data/processed/`, `data/indexes/`). Git cannot re-include a file inside an ignored directory. Separately, `data/evaluation/` (exam-derived, private) was not ignored at all.
- **Fix:** Changed to `data/processed/*`, `data/indexes/*` and `data/evaluation/*`, each with a `!…/.gitkeep` exception. Removed the stale `raw_notes/` and `raw_transcriptions/` entries.
- **Tests Added:** None (configuration). Verified manually, as below.
- **Verification:** `git add -A --dry-run` lists all three `.gitkeep` files and no raw or private files. `git check-ignore` confirms `data/raw/…pptx`, `data/processed/x.json`, `data/evaluation/x.jsonl`, `.env` and `reports/r.json` are ignored.

<!-- Template:
## YYYY-MM-DD — Short Issue Title
- **Symptom:**
- **Root Cause:**
- **Fix:**
- **Tests Added:**
- **Verification:**
-->
