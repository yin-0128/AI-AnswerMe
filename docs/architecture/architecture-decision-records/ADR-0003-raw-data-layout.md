# ADR-0003: Raw data layout, naming and Git policy

- **Status:** Accepted (user confirmed current layout 2026-12-04)
- **Date:** 2026-12-06 (recorded)

## Decision

```text
data/raw/
├── lecture_notes/<subject_id>/<prefix>_notes_<NN>.{pdf,pptx}     # production corpus
├── past_year_papers/<subject_id>/<COURSECODE>_<MONTH><YYYY>.pdf  # evaluation question sources
└── supplementary_transcripts/<subject_id>/<prefix>_recording_<NN>_transcript.json  # archived, excluded (ADR-0002)
```

- `subject_id` ∈ {`tcpip_internetworking`, `oosad`, `operating_systems`}. Prefixes: `tcpip`, `oosad`, `os`.
- Files under `data/raw/` are **immutable** once placed. A corrected file is added as a new file, and the old one is retired through the manifest. It is never edited in place.
- **Exam papers** keep the owner's original naming, `<COURSECODE>_<MONTH><YYYY>.pdf` (e.g. `UCCD2103_MAY2024.pdf`). It already carries the course code, exam month and year, and the files stay immutable. 15 papers were placed on 2026-12-06, 5 per subject:

  | subject_id | Course code | Papers |
  |---|---|---|
  | `oosad` | UCCD2003 | SEP2024, MAY2025, OCT2025, DEC2025, MAY2026 |
  | `operating_systems` | UCCD2103 | MAY2023, MAY2024, DEC2024, MAY2025, DEC2025 |
  | `tcpip_internetworking` | UCCN2243 | MAY2024, SEP2024, MAY2025, OCT2025, MAY2026 |

  `paper_id` = the filename stem (e.g. `UCCD2103_MAY2024`). `record_id` = `<paper_id>-<Q><sub>` (e.g. `UCCD2103_MAY2024-Q1A`). Asset IDs append `-QIMG-NN` or `-AIMG-NN`.
- `source_id` = `<subject_id>:<filename stem>`. The SHA-256 content hash is stored alongside it to detect changed or duplicate content.

## Git policy

`data/raw/`, `data/processed/*`, `data/indexes/*`, `data/evaluation/*`, the asset images and `reports/*` are ignored. Only `.gitkeep` placeholders are tracked. Evaluation data is kept private because it is derived from private exam papers. Revisit if the repository is confirmed private and versioning datasets in Git becomes more valuable than a separate backup.

## Consequences

- Stable, readable IDs that don't depend on display titles.
- Datasets and course files need their own backup, since Git does not hold them. Use `python scripts/backup_data.py --dest <folder outside the project>`. Run it after every labelling session. See [setup-and-deployment.md](../../operations/setup-and-deployment.md#backup).
