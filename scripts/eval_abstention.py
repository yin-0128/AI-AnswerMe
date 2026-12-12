"""Run the answer pipeline on abstention probes and count missed abstentions.

    python scripts/eval_abstention.py                      # configs/generation.json, dev probes
    python scripts/eval_abstention.py --config configs/experiments/<x>.json --cold

Probes: data/evaluation/abstention/probes.jsonl (dataset-governance.md §7). Writes
reports/abstention/<timestamp>-<config_version>-probes.{md,json}. The held-out splits (test,
holdout) are refused without --allow-test. False abstentions on answerable questions come from
scripts/eval_generation.py on the exam dataset.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.application.answering import (  # noqa: E402
    build_answerer,
    build_routed_answerer,
    load_config,
)
from ai_answerme.evaluation.abstention import run_abstention_eval, write_report  # noqa: E402
from ai_answerme.evaluation.retrieval_eval import load_documents  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs/generation.json")
    parser.add_argument(
        "--probes", type=Path, default=PROJECT_ROOT / "data/evaluation/abstention/probes.jsonl"
    )
    parser.add_argument("--split", default="development")
    parser.add_argument(
        "--allow-test", action="store_true", help="allow a held-out split (test or holdout)"
    )
    parser.add_argument(
        "--cold",
        action="store_true",
        help="load the answer model fresh for each question (repeatable answers; slower)",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    docs = load_documents(PROJECT_ROOT / "data/processed")
    overrides = {"keep_alive": 0} if args.cold else None
    if "routing" in config:
        answerer, info = build_routed_answerer(config, PROJECT_ROOT, docs, llm_overrides=overrides)
        generators = [a.generator for a in answerer.answerers.values()]
    else:
        answerer, info = build_answerer(config, PROJECT_ROOT, docs, llm_overrides=overrides)
        generators = [answerer.generator]
    info["ollama_env"] = {k: v for k, v in sorted(os.environ.items()) if k.startswith("OLLAMA_")}
    if args.cold:
        info["cold_model"] = True
        for generator in generators:
            generator.unload()
    result = run_abstention_eval(config, answerer, args.probes, args.split, args.allow_test, info)
    path = write_report(result, PROJECT_ROOT / "reports/abstention")
    s = result["summary"]
    print(f"Probes: {s['probes']}  abstained: {s['abstained']}  missed: {s['missed']}")
    for key in ("by_subject", "by_kind", "by_route"):
        print(f"  {key}: {s[key]}")
    print(f"Report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
