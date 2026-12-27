# Threat Model

**Status:** Reviewed in Phase 6 hardening · **Last updated:** 2026-12-11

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
| T1 | Malformed or malicious PDF/PPTX crashes the parser or exhausts memory | Signature check; size limit (e.g. 100 MB); page/slide limit; catch and report per file without aborting the run. **No per-file parse timeout yet** (see §5) | `test_ingestion.py`: fake-extension, empty and oversize files; pipeline records parser failures per file |
| T2 | ZIP bomb in PPTX/DOCX (both are ZIP containers) | Check total uncompressed size and entry count before parsing (the absolute size cap also bounds high-ratio members) | `test_hardening.py`: 200 KB member compressed to under 5 KB is rejected; `test_ingestion.py`: entry count |
| T3 | Path traversal via ZIP entries or filenames | Never extract archives to disk by entry name; generate asset filenames from IDs; **reject containers with absolute, drive-qualified or `..` entry names** (2026-12-10) | `test_hardening.py`: 5 unsafe entry-name forms rejected, nested names accepted |
| T4 | Active content (macros, OLE, embedded objects) | Never execute; `.pptm`/`.docm` rejected; embedded objects reported, not opened | `test_ingestion.py`: `.pptm` and `vbaProject.bin` rejected |
| T5 | **Prompt injection via document text** (e.g. "ignore previous instructions" inside a slide) | System prompt treats context as data; context in delimited blocks; post-check that citations resolve; no actions available to the LLM (the only tool, a calculator, is in no adopted config) | `test_hardening.py`: for every prompt version, injected text stays in the excerpt block and the system prompt is unchanged |
| T6 | Answer leakage (reference answers in the index) | Ingestion allow-list of corpus folders; automated test | See dataset-governance §5 |
| T7 | Private materials pushed to a remote | `.gitignore` for `data/raw`, `data/evaluation`, etc.; check `git status` before the first push | `git check-ignore` check |
| T8 | Secrets leaked in logs or Git | `.env` ignored; settings never log secret values; `.env.example` placeholders only | Review |
| T9 | Sensitive content in logs | Log IDs, counts and timings, not full document text or full prompts (debug-level only, local) | Review |
| T10 | Dependency compromise or known vulnerabilities | Minimal dependencies; security floors for vulnerable indirect dependencies in `pyproject.toml`; `pip-audit` locally and in CI, blocking | CI: `pip-audit` on PyPI packages, plus a version-number audit of the CPU torch wheels |
| T12 | Student app reachable from the network, or reporting usage to a third party (Streamlit listens on all interfaces and sends usage statistics unless configured) | `.streamlit/config.toml` (2026-12-11): `server.address = 127.0.0.1`, `gatherUsageStats = false`, headless, error details and developer toolbar hidden, file-watch reruns off, 1 MB upload cap. The app must be started from the project root to read it | `test_streamlit_config.py`: local binding, statistics off, hidden details, every key a real Streamlit option. Manual check 2026-12-11: `netstat` shows `127.0.0.1:8501` only |
| T13 | Data leak through rendered answers: injected slide text makes the model write a Markdown image whose URL the browser fetches on display | The presenter shows images, inline links and link definitions in answers as plain text and warns the student (2026-12-11). HTML stays escaped (`unsafe_allow_html` never used). Citation labels like `[S1]` are untouched | `test_ui_presenter.py`: 5 forms; none of 1,473 stored answers is changed |
| T14 | Another website open in the same browser reads chats or sends commands to the new app's local API (ADR-0007) | Listens on `127.0.0.1` only; requests with another `Host`, `Origin` or `Sec-Fetch-Site` are refused; 64 KB body limit; a strict content policy that loads nothing from outside; no HTML, links or images from answers | `test_api.py` (guard, headers), `AnswerText.test.tsx` (nothing in an answer is live) |
| T11 | Unbounded OCR or LLM resource use | Page caps for OCR; request timeouts (answer model 600 s, embeddings 120 s); `num_predict` and `num_ctx` in every generation config | `test_hardening.py`: every generation config bounded, default routes resolve, finite client timeouts |

## 4. Out of scope (MVP)

Authentication, multi-tenant isolation, network attackers, at-rest encryption. These are revisited before any shared deployment.

## 5. Known gaps and open decisions (2026-12-10)

- **T10, two accepted advisories (2026-12-23):** CI ignores these two IDs only; any other finding still fails the build. Neither affected feature is used by this project's code.
  - **CVE-2026-137940, `pillow` 13.0.0:** a crafted TIFF can crash a program that runs an `ImageMath` divide or modulo. No fixed release exists yet. Upgrade and remove the exception when one does.
  - **CVE-2026-145808, `transformers` 5.20.2:** affects the `transformers serve` web server, which is never started here. Fixed in 5.25.0. Docling uses this package to read the PDFs, so the upgrade needs a parser check first (setup-and-deployment.md §1). Remove the exception with that upgrade.
- **T10, known vulnerabilities: resolved 2026-12-10.** `pip-audit` reported 89 findings in `pillow` 12.3.0, `filelock` 4.1.0 and `soupsieve` 2.10, all indirect. Every fix needed Python 3.11 or newer.
  - **Owner decision:** the project moved to **Python 3.12**.
    - Upgraded `streamlit` 1.65.0 → 1.68.0, because 1.65.0 capped pillow below 13.
    - Added the security floors `pillow>=13.0` and `filelock>=4.3`, and build `setuptools>=84.1`.
    - Result: now `pillow` 13.0.0, `filelock` 4.4.2, `soupsieve` 4.1.4, `setuptools` 84.2.1. `pip-audit`: no known vulnerabilities.
  - **CUDA torch:** pip-audit skips the CUDA `torch`/`torchvision` builds because they are not on PyPI. Their version numbers (2.14.1 / 0.29.1) were audited separately: none found.
  - **Checks after the upgrade:**
    - 277 tests pass;
    - re-parsing the 41 lecture-note files with the pinned parser versions (`constraints.txt`): 39 identical; 2 differ only in sub-point figure positions, text identical (progress log);
    - the validation retrieval run matches the earlier report line for line.
  - **CI:** the audit is now blocking.
- **T1, parse timeout:** a hung parser (Docling or python-pptx on a crafted file) would block an ingestion run. Enforcing a timeout needs each parse in a separate process. It is deferred because ingestion is an offline, owner-run step on approved files. Revisit before accepting uploads from anyone else.

