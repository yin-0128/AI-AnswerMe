"""Build the answer judge's tuning pool from Claude-scored development runs.

    python scripts/make_judge_pool.py reports/generation/<run>.json [...] \
        --name judge-pool-v1 [--per-code 20] [--seed 13]

Writes reports/generation/<name>.json (a report-like file whose rows are copied from the
runs, each with its ``source_run``) and <name>.scores.json (Claude's codes), so
scripts/judge_generation_run.py can judge it like any run. One answer per record; X, T and
decline records are left out (judge-design.md §5). Only development runs are accepted.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.evaluation.answer_scores import load_scores  # noqa: E402
from ai_answerme.evaluation.judge import build_pool  # noqa: E402

OUT_DIR = PROJECT_ROOT / "reports" / "generation"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runs", type=Path, nargs="+", help="scored development reports")
    parser.add_argument("--name", required=True)
    parser.add_argument("--per-code", type=int, default=20)
    parser.add_argument("--seed", type=int, default=13)
    args = parser.parse_args()

    runs, chunking = [], set()
    for path in args.runs:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["split"] != "development":
            parser.error(f"{path.name} is a {report['split']} run; the pool uses development")
        chunking.add(report["info"]["retrieval_config"]["chunking"]["version"])
        runs.append((path.name, report["per_record"], load_scores(path)["scores"]))
    if len(chunking) != 1:
        parser.error(f"runs use different chunking versions: {sorted(chunking)}")

    quota = dict.fromkeys(("C", "P", "W"), args.per_code)
    pool = build_pool(runs, quota, args.seed)
    first = json.loads(args.runs[0].read_text(encoding="utf-8"))
    out = {
        "experiment_id": args.name,
        "note": "Judge tuning pool (judge-design.md §5): answers copied from scored dev runs.",
        "split": "development",
        "sources": [p.name for p in args.runs],
        "quota": quota,
        "seed": args.seed,
        "info": {"retrieval_config": first["info"]["retrieval_config"]},
        "per_record": [item["row"] for item in pool],
    }
    scores = {
        "scorer": "claude",
        "scale": "C/P/W/X/T",
        "scores": {item["record_id"]: item["code"] for item in pool},
        "carried_from": {item["record_id"]: item["row"]["source_run"] for item in pool},
    }
    path = OUT_DIR / f"{args.name}.json"
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    scores_file = OUT_DIR / f"{args.name}.scores.json"
    scores_file.write_text(json.dumps(scores, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Pool: {path} ({len(pool)} answers)")
    print("  codes:", dict(Counter(i["code"] for i in pool)))
    print("  subjects:", dict(Counter(i["row"]["subject_id"] for i in pool)))
    print("  types:", dict(Counter(i["row"]["question_type"] for i in pool)))
    print("  source runs:", dict(Counter(i["row"]["source_run"][:24] for i in pool)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
