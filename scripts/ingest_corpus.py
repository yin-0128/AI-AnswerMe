"""Ingest approved lecture notes into canonical documents.

    python scripts/ingest_corpus.py                     # all subjects, reuse cache
    python scripts/ingest_corpus.py --subject oosad     # one subject
    python scripts/ingest_corpus.py --force             # ignore cache, re-parse everything

Writes data/processed/documents/<subject>/<stem>.json, data/processed/corpus_manifest.json
and reports/ingestion/<run_id>.{md,json}. Exit code 1 if any file failed or was rejected.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.ingestion.pipeline import IngestionPaths, IngestionPipeline  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--subject", action="append", help="Limit to subject_id (repeatable)")
    parser.add_argument("--force", action="store_true", help="Ignore cache and re-parse")
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs/ingestion.json")
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    paths = IngestionPaths(
        raw_root=PROJECT_ROOT / "data/raw",
        processed_root=PROJECT_ROOT / "data/processed",
        reports_dir=PROJECT_ROOT / "reports/ingestion",
    )
    run = IngestionPipeline(config, paths).run(subjects=args.subject, force=args.force)
    print(f"\nCorpus version {run.corpus_version}; report: {run.report_path}")
    return 1 if run.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
