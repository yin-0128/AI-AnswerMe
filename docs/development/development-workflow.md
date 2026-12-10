# Development Workflow

**Last updated:** 2026-12-06

## Environment

```bash
python -m venv .venv
.venv\Scripts\activate          # PowerShell: .venv\Scripts\Activate.ps1
pip install -e .[dev]
```

Python 3.10+ (verified 3.10.11). Runtime dependencies are added to `pyproject.toml` only when a phase needs them, with a reason in the progress log.

## Checks

```bash
ruff check .            # lint
ruff format --check .   # formatting
pytest                  # tests (unit/integration/regression)
pip-audit --skip-editable  # known vulnerabilities in installed packages
```

**CI** (`.github/workflows/ci.yml`, GitHub Actions) runs these on every push to `main` and on every pull request.
- It runs on Python 3.10 (the local version) and 3.12 (a readiness check for an upgrade).
- It installs CPU PyTorch.
- pip-audit is report-only for now (see threat-model.md T10).
- CI uses only the synthetic fixtures. On 2026-12-10 the full suite passed in a clean clone with no `data/` content.

Tests must not depend on private materials in `data/raw/` or on local models. Use small synthetic fixtures in `tests/fixtures/`. Tests that need real data or Ollama are marked (e.g. `@pytest.mark.local_data`) and skipped by default.

## Working loop

Follow CLAUDE.md §17.2: inspect → plan → define tests → smallest change → run checks → update docs/logs → report. Record milestones in [progress-log.md](../logs/progress-log.md) and reproducible bugs in [fix-log.md](../logs/fix-log.md).

## Git

- Local repository on `main`. No remote yet. Before adding a remote, run `git status` and confirm no private data is tracked.
- Line endings are normalised to LF via `.gitattributes`.
