"""Run a retrieval experiment on the evaluation dataset.

    python scripts/eval_retrieval.py                       # latest eval-all dataset, development
    python scripts/eval_retrieval.py --split validation
    python scripts/eval_retrieval.py --config configs/retrieval.json --dataset <path>

Needs processed documents (scripts/ingest_corpus.py). Writes the chunk file to
data/processed/chunks/ and reports to reports/retrieval/<experiment>-<config>.{md,json}.
The test split is refused unless --allow-test is given (final runs only).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.evaluation.retrieval_eval import (  # noqa: E402
    RetrievalPaths,
    run_retrieval_eval,
    write_report,
)


def latest_dataset(datasets_dir: Path) -> Path:
    found = []
    for p in datasets_dir.glob("eval-all-v*.jsonl"):
        m = re.fullmatch(r"eval-all-v(\d+)\.(\d+)\.jsonl", p.name)
        if m:
            found.append(((int(m[1]), int(m[2])), p))
    if not found:
        raise FileNotFoundError(f"no eval-all-v*.jsonl in {datasets_dir}")
    return max(found)[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs/retrieval.json")
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--split", choices=["development", "validation", "test"])
    parser.add_argument("--allow-test", action="store_true")
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    dataset = args.dataset or latest_dataset(PROJECT_ROOT / "data/evaluation/datasets")
    paths = RetrievalPaths(
        processed_root=PROJECT_ROOT / "data/processed",
        dataset=dataset,
        reports_dir=PROJECT_ROOT / "reports/retrieval",
    )
    result = run_retrieval_eval(config, paths, split=args.split, allow_test=args.allow_test)
    report = write_report(result, paths.reports_dir)
    print(json.dumps({"records": result["records"], **result["metrics"]}, indent=1))
    print(f"Report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
