"""Judge a generation run's answers with the local answer judge (triage only, not a reading).

    python scripts/judge_generation_run.py reports/generation/<run>.json \
        [--only-records-in <scores.json>] [--skip-records-in <scores.json>] [--limit N]

Writes <run>.judge.json next to the report (private, like all reports) and saves after every
answer, so a stopped run resumes where it left off. Prints agreement with Claude's reading
(<run>.scores.json) when it exists. Design, calibration split and decision rule:
docs/design/judge-design.md. Needs Ollama with qwen3:8b; nothing else may use the GPU.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.evaluation.answer_scores import load_scores, scores_path  # noqa: E402
from ai_answerme.evaluation.judge import (  # noqa: E402
    CORRECTNESS_PROMPTS,
    CORRECTNESS_SCHEMA,
    compare_with_reader,
    judge_rows,
)
from ai_answerme.generation.llm import OllamaChat  # noqa: E402

JUDGE_OPTIONS = {"num_ctx": 16384, "temperature": 0, "seed": 1, "num_predict": 1500}


def _record_ids(path: Path) -> set[str]:
    return set(json.loads(path.read_text(encoding="utf-8"))["scores"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path, help="generation report JSON")
    parser.add_argument(
        "--prompt", default="judge-correct-0.1", choices=sorted(CORRECTNESS_PROMPTS)
    )
    parser.add_argument("--model", default="qwen3:8b")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--only-records-in", type=Path, help="judge only these records")
    parser.add_argument("--skip-records-in", type=Path, help="do not judge these records")
    parser.add_argument("--limit", type=int, help="judge at most N records (a trial run)")
    args = parser.parse_args()

    report = json.loads(args.run.read_text(encoding="utf-8"))
    rows = report["per_record"]
    select = {r["record_id"] for r in rows}
    if args.only_records_in:
        select &= _record_ids(args.only_records_in)
    if args.skip_records_in:
        select -= _record_ids(args.skip_records_in)
    if args.limit is not None:
        select = {r["record_id"] for r in rows if r["record_id"] in select}
        select = set(sorted(select)[: args.limit])

    out_path = args.run.with_name(args.run.name.removesuffix(".json") + ".judge.json")
    saved = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    judge = OllamaChat(
        args.model, args.base_url, JUDGE_OPTIONS, think=False, format=CORRECTNESS_SCHEMA
    )
    doc = {
        "note": "Answer judge (triage only; not a reading). docs/design/judge-design.md",
        "report": args.run.name,
        "prompt_version": args.prompt,
        "model_info": judge.model_info(),
        "options": JUDGE_OPTIONS,
        "updated": None,
        "results": dict(saved.get("results", {})),
    }

    def save(record_id: str, result: dict) -> None:
        doc["results"][record_id] = result
        doc["updated"] = datetime.now(UTC).isoformat(timespec="seconds")
        out_path.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
        detail = result.get("code") or result.get("reason") or result.get("error")
        print(f"{record_id}: {result['status']} {detail}")

    results = judge_rows(judge, args.prompt, rows, doc["results"], select, on_result=save)
    doc["results"].update(results)
    doc["updated"] = datetime.now(UTC).isoformat(timespec="seconds")
    out_path.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Judge results: {out_path}")

    if scores_path(args.run).exists():
        reader = load_scores(args.run)["scores"]
        chosen = {k: v for k, v in doc["results"].items() if k in select}
        c = compare_with_reader(chosen, reader)
        print(
            f"Against Claude's reading: n {c['n']}, exact {c['exact']:.0%}, kappa "
            f"{c['kappa'] if c['kappa'] is None else round(c['kappa'], 2)}, judge higher "
            f"{c['judge_higher']}, lower {c['judge_lower']}, failed {c['failed']}"
        )
        for d in c["disagreements"]:
            print(f"  {d['record_id']}: Claude {d['reader']}, judge {d['judge']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
