"""Run grounded generation on an evaluation split and write a report plus a rubric sheet.

    python scripts/eval_generation.py                      # configs/generation.json, dev split
    python scripts/eval_generation.py --config configs/experiments/<x>.json
    python scripts/eval_generation.py --config configs/experiments/route-0.1.json  # routed
    python scripts/eval_generation.py --cold   # fresh model per question: repeatable answers

Writes reports/generation/<timestamp>-<config_version>.{md,json,rubric.csv}. The held-out
splits (test, holdout) are refused without --allow-test.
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
from ai_answerme.evaluation.dataset_builder import latest_dataset  # noqa: E402
from ai_answerme.evaluation.generation_eval import run_generation_eval, write_report  # noqa: E402
from ai_answerme.evaluation.oracle import OracleRetriever  # noqa: E402
from ai_answerme.evaluation.retrieval_eval import load_documents  # noqa: E402
from ai_answerme.retrieval.chunking import chunk_corpus  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs/generation.json")
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--split")
    parser.add_argument(
        "--allow-test", action="store_true", help="allow a held-out split (test or holdout)"
    )
    parser.add_argument(
        "--oracle-context",
        action="store_true",
        help="diagnostic: give the model the labelled relevant pages instead of retrieved ones",
    )
    parser.add_argument(
        "--records",
        type=Path,
        help="file of record IDs (one per line): run only those records of the split; earlier "
        "parts still come from the whole dataset",
    )
    parser.add_argument(
        "--cold",
        action="store_true",
        help="load the answer model fresh for each question (repeatable answers; slower)",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    dataset = args.dataset or latest_dataset(PROJECT_ROOT / "data/evaluation/datasets")
    docs = load_documents(PROJECT_ROOT / "data/processed")
    overrides = {"keep_alive": 0} if args.cold else None
    if "routing" in config:
        answerer, info = build_routed_answerer(config, PROJECT_ROOT, docs, llm_overrides=overrides)
        generators = [a.generator for a in answerer.answerers.values()]
    else:
        answerer, info = build_answerer(config, PROJECT_ROOT, docs, llm_overrides=overrides)
        generators = [answerer.generator]
    # Ollama server settings change the arithmetic (e.g. OLLAMA_KV_CACHE_TYPE). They are read
    # from this shell, so start the server and this script with the same OLLAMA_* values.
    info["ollama_env"] = {k: v for k, v in sorted(os.environ.items()) if k.startswith("OLLAMA_")}
    if args.cold:
        info["cold_model"] = True
        for generator in generators:  # start from an unloaded model and an empty cache
            generator.unload()
    if args.oracle_context and "routing" in config:
        parser.error("--oracle-context is not supported with a routing config")
    if args.oracle_context:
        retrieval_cfg = info["retrieval_config"]
        chunks = chunk_corpus(docs, retrieval_cfg["chunking"])
        answerer.retriever = OracleRetriever(answerer.retriever, chunks)
    record_ids = None
    if args.records:
        lines = args.records.read_text(encoding="utf-8").splitlines()
        record_ids = {line.strip() for line in lines if line.strip()}
    result = run_generation_eval(
        config, answerer, dataset, args.split, args.allow_test, info, record_ids
    )
    path = write_report(result, PROJECT_ROOT / "reports/generation")
    print(f"Dataset: {dataset.name}")
    for key, value in result["summary"].items():
        print(f"  {key}: {value}")
    print(f"Report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
