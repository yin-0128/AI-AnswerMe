# AI-ANSWERME

Course-material-grounded, evaluation-driven educational RAG application for university study materials.

## Initial Pilot Subjects

| Subject ID | Display Title |
|---|---|
| `tcpip_internetworking` | TCP/IP Internetworking, Internetwork Principles & Practices |
| `oosad` | Object-Oriented System Analysis and Design (OOSAD) |
| `operating_systems` | Operating Systems |

## Development Setup

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows (use source .venv/bin/activate on Linux/macOS)
pip install -e .[dev]
ruff check . && pytest
```

Private course materials go in `data/raw/` (ignored by Git). See [docs/development/development-workflow.md](docs/development/development-workflow.md).

## Project Structure

See [CLAUDE.md](CLAUDE.md) for the master engineering guide, data policies, and phased roadmap.

- `docs/` — Architecture, design, data schemas, evaluation, security, development, operations, and progress/fix logs
- `src/ai_answerme/` — Modular monolith application package
- `scripts/` — CLI utilities (e.g., DOCX-to-JSONL converter, ingestion/evaluation scripts)
- `data/` — Raw materials (ignored by Git), processed canonical representations, indexes, evaluation datasets, and visual assets
- `tests/` — Unit, integration, regression tests, and synthetic test fixtures
- `reports/` — Ingestion, conversion, validation, and experiment benchmark reports
