# ADR-0002: Exclude lecture-recording transcripts from the MVP corpus

- **Status:** Accepted (user confirmed 2026-12-04; see progress log)
- **Date:** 2026-12-06 (recorded)

## Context

68 ASR transcript JSON files exist in `data/raw/supplementary_transcripts/` (TCP/IP 26, OOSAD 19, OS 23). The 2026-12-02 audit found:

- heavy ASR distortion of technical terms;
- no timestamps and no link to slide or page, so citations could not point to a verifiable location;
- a lot of non-academic content (classroom logistics, lab walkthroughs).

CLAUDE.md §2.2 allows transcripts only as supplementary material, and only if explicitly approved.

## Decision

Exclude transcripts from the MVP retrieval corpus. Keep them archived and unchanged in `data/raw/supplementary_transcripts/`. Ingestion must not read that folder.

## Alternatives considered

- **Include as-is:** would bring mis-transcribed terms into answers, with citations that can't be checked.
- **Clean and align to slides:** expensive, and quality is uncertain. Possible later as a separately evaluated experiment.

## Consequences

- The corpus consists of lecture notes only. Some verbal explanations from lectures are unavailable.
- Revisit if retrieval evaluation shows systematic gaps that transcripts could fill. Any inclusion needs provenance labelling (`source_type = transcript`) and a separate evaluation.
