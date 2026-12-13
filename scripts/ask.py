"""Ask one question and print a grounded answer with its evidence (developer tool).

    python scripts/ask.py "What is a process control block?" --subject operating_systems

Uses configs/generation.json (and the retrieval config it names). Needs Ollama running and
the processed corpus in data/processed/. Each question (or failure) is traced to
data/traces/<date>.jsonl (observability/tracing.py); ``--no-trace`` turns that off.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.application.answering import (  # noqa: E402
    build_answerer,
    build_routed_answerer,
    load_config,
)
from ai_answerme.evaluation.retrieval_eval import load_documents  # noqa: E402
from ai_answerme.observability.tracing import (  # noqa: E402
    TraceWriter,
    answer_trace,
    error_trace,
    new_trace_id,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("question")
    parser.add_argument("--subject", help="subject_id filter, e.g. operating_systems")
    parser.add_argument("--marks", type=float)
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs/generation.json")
    parser.add_argument("--trace-dir", type=Path, default=PROJECT_ROOT / "data/traces")
    parser.add_argument("--no-trace", action="store_true", help="do not write a trace")
    args = parser.parse_args()

    config = load_config(args.config)
    docs = load_documents(PROJECT_ROOT / "data/processed")
    if "routing" in config:
        answerer, info = build_routed_answerer(config, PROJECT_ROOT, docs)
    else:
        answerer, info = build_answerer(config, PROJECT_ROOT, docs)
    writer = None if args.no_trace else TraceWriter(args.trace_dir)
    trace_id = new_trace_id()
    try:
        answer = answerer.answer(args.question, args.subject, args.marks)
    except Exception as exc:
        if writer:
            writer.write(error_trace(args.question, args.subject, exc, trace_id=trace_id))
        raise
    if writer:
        retrieval_version = info.get("retrieval_config", {}).get("config_version")
        trace = answer_trace(answer, trace_id=trace_id, retrieval_config_version=retrieval_version)
        if writer.write(trace):
            print(f"Trace: {trace_id} in {args.trace_dir}")

    print(answer.text)
    print("\nSources cited:")
    for e in answer.cited_evidence:
        print(f"  [{e.label}] {e.location}")
    if answer.invalid_labels:
        print(f"  WARNING: cited labels that were not supplied: {answer.invalid_labels}")
    if not answer.cited_labels and not answer.insufficient_evidence:
        print("  WARNING: the answer cites no evidence")
    print(f"\nEvidence supplied: {', '.join(e.label + '=' + e.location for e in answer.evidence)}")
    print(f"Timing: {answer.timing}")
    if answer.route:
        print(f"Route: {answer.route} (rule: {answer.route_rule or 'default'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
