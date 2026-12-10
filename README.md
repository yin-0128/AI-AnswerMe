# AI-ANSWERME

Course-material-grounded, evaluation-driven educational RAG application for university study materials.

## Initial Pilot Subjects

| Subject ID | Course Code | Display Title |
|---|---|---|
| `tcpip_internetworking` | UCCN2243 | TCP/IP Internetworking, Internetwork Principles & Practices |
| `oosad` | UCCD2003 | Object-Oriented System Analysis and Design (OOSAD) |
| `operating_systems` | UCCD2103 | Operating Systems |

Course materials are private and are **not** included in this repository.

## Development Setup

```bash
py -3.12 -m venv .venv
.venv\Scripts\activate        # Windows (use source .venv/bin/activate on Linux/macOS)
pip install -c constraints.txt -e ".[dev,ui]"
ruff check . && pytest
```

`constraints.txt` pins the exact versions the stored corpus was parsed with. For GPU ingestion, a new machine and the student app (`streamlit run src/ai_answerme/ui/streamlit_app.py`, from the project root), see the runbook in [setup-and-deployment.md](docs/operations/setup-and-deployment.md) §6. Measured speed and memory are in §7, and known limitations in §8.

Private course materials go in `data/raw/` (ignored by Git). See [docs/development/development-workflow.md](docs/development/development-workflow.md) and [docs/operations/setup-and-deployment.md](docs/operations/setup-and-deployment.md) (what to install per phase, backups).

## Project Structure

See [CLAUDE.md](CLAUDE.md) for the master engineering guide, data policies, and phased roadmap.

- `docs/` — Architecture, design, data schemas, evaluation, security, development, operations, and progress/fix logs
- `src/ai_answerme/` — Modular monolith application package
- `scripts/` — CLI utilities (e.g., DOCX-to-JSONL converter, ingestion/evaluation scripts)
- `data/` — Raw materials (ignored by Git), processed canonical representations, indexes, evaluation datasets, and visual assets
- `tests/` — Unit, integration, regression tests, and synthetic test fixtures
- `reports/` — Ingestion, conversion, validation, and experiment benchmark reports
