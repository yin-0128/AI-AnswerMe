# ADR-0003: Raw data layout, naming and Git policy

- **Status:** Accepted (user confirmed current layout 2026-12-04)
- **Date:** 2026-12-06 (recorded)

## Decision

```text
data/raw/
├── lecture_notes/<subject_id>/<prefix>_notes_<NN>.{pdf,pptx}     # production corpus
├── past_year_papers/<subject_id>/                                # evaluation question sources
└── supplementary_transcripts/<subject_id>/<prefix>_recording_<NN>_transcript.json  # archived, excluded (ADR-0002)
```

- `subject_id` ∈ {`tcpip_internetworking`, `oosad`, `operating_systems`}. Prefixes: `tcpip`, `oosad`, `os`.
- Files under `data/raw/` are **immutable** once placed. A corrected file is added as a new file, and the old one is retired through the manifest. It is never edited in place.
- Proposed naming for exam papers: `<prefix>_exam_<YYYY>_<session>.pdf`, e.g. `os_exam_2024_t1.pdf`. `session` is `unknown` if the paper doesn't state it.
- `source_id` = `<subject_id>:<filename stem>`. The SHA-256 content hash is stored alongside it to detect changed or duplicate content.

## Git policy

`data/raw/`, `data/processed/*`, `data/indexes/*`, `data/evaluation/*`, the asset images and `reports/*` are ignored. Only `.gitkeep` placeholders are tracked. Evaluation data is kept private because it is derived from private exam papers. Revisit if the repository is confirmed private and versioning datasets in Git becomes more valuable than a separate backup.

## Consequences

- Stable, readable IDs that don't depend on display titles.
- Datasets and course files need their own backup, since Git does not hold them.
