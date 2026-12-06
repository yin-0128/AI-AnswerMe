"""Build an immutable, versioned evaluation dataset from converted records.

Example:
    python scripts/build_eval_dataset.py --version 0.1 --note "Pilot: Step A labels, 3 papers"

Writes data/evaluation/datasets/eval-all-v<version>.{jsonl,assets.jsonl,manifest.json}
and prepends an entry to data/evaluation/CHANGELOG.md.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.evaluation.dataset_builder import DatasetBuildError, build_dataset  # noqa: E402
from ai_answerme.evaluation.docx_converter import load_dataset_config  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", required=True, help="MAJOR.MINOR, e.g. 0.1")
    parser.add_argument("--note", required=True, help="Why this version exists")
    parser.add_argument(
        "--config", type=Path, default=PROJECT_ROOT / "configs/evaluation_dataset.json"
    )
    args = parser.parse_args()
    evaluation = PROJECT_ROOT / "data/evaluation"
    try:
        result = build_dataset(
            project_root=PROJECT_ROOT,
            records_dir=evaluation / "records",
            datasets_dir=evaluation / "datasets",
            changelog_path=evaluation / "CHANGELOG.md",
            config=load_dataset_config(args.config),
            version=args.version,
            note=args.note,
            today=date.today(),
        )
    except DatasetBuildError as exc:
        print("Dataset NOT built:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print(
        f"Built {result.dataset_path} ({len(result.records)} records; "
        f"+{len(result.added)} ~{len(result.changed)} -{len(result.removed)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
