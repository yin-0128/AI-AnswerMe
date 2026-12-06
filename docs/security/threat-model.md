# Threat Model

**Status:** Draft for review (Phase 0) · **Last updated:** 2026-12-06

## 1. Deployment assumption (MVP)

Single user, one local Windows machine. The UI and API bind to `127.0.0.1` only, with no authentication. Ollama runs locally. Any LAN, multi-user or public exposure **invalidates this model** and requires access control and a revision of this document first.

## 2. Assets

| Asset | Why it matters |
|---|---|
| Lecture notes, exam papers (`data/raw/`) | Private/licensed course material; must not be published |
| Evaluation dataset (`data/evaluation/`) | Hours of human work; integrity determines whether results are valid |
| Indexes, processed data | Reproducible but costly to rebuild |
| Secrets in `.env` (future API keys) | Misuse or cost |

## 3. Threats and mitigations

| # | Threat | Mitigation | Test |
|---|---|---|---|
| T1 | Malformed or malicious PDF/PPTX crashes the parser or exhausts memory | Signature check; size limit (e.g. 100 MB); page/slide limit; per-file parse timeout; catch and report per file without aborting the run | Fixture: truncated PDF, fake-extension file |
| T2 | ZIP bomb in PPTX/DOCX (both are ZIP containers) | Check total uncompressed size, ratio and entry count before parsing | Fixture: high-ratio zip |
| T3 | Path traversal via ZIP entries or filenames | Never extract archives to disk by entry name; generate asset filenames from IDs; resolve paths and assert they stay under `data/` | Fixture: `../` entry name |
| T4 | Active content (macros, OLE, embedded objects) | Never execute; `.pptm`/`.docm` rejected; embedded objects reported, not opened | Fixture: `.pptm` rejected |
| T5 | **Prompt injection via document text** (e.g. "ignore previous instructions" inside a slide) | System prompt treats context as data; context in delimited blocks; post-check that citations resolve; no tools or actions available to the LLM | Regression case with injected text |
| T6 | Answer leakage (reference answers in the index) | Ingestion allow-list of corpus folders; automated test | See dataset-governance §5 |
| T7 | Private materials pushed to a remote | `.gitignore` for `data/raw`, `data/evaluation`, etc.; check `git status` before the first push | `git check-ignore` check |
| T8 | Secrets leaked in logs or Git | `.env` ignored; settings never log secret values; `.env.example` placeholders only | Review |
| T9 | Sensitive content in logs | Log IDs, counts and timings, not full document text or full prompts (debug-level only, local) | Review |
| T10 | Dependency compromise | Minimal, pinned dependencies; `pip-audit` in CI (Phase 6) | CI |
| T11 | Unbounded OCR or LLM resource use | Page caps for OCR; request timeout and max tokens for LLM calls | Config tests |

## 4. Out of scope (MVP)

Authentication, multi-tenant isolation, network attackers, at-rest encryption. These are revisited before any shared deployment.
