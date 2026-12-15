"""Judge a generation run's answers with the local answer judge (triage only, not a reading).

    python scripts/judge_generation_run.py reports/generation/<run>.json \
        [--part correctness|faithfulness] [--only-records-in <scores.json>] \
        [--skip-records-in <scores.json>] [--limit N]

Writes <run>.judge.json next to the report (private, like all reports) and saves after every
answer, so a stopped run resumes where it left off. Correctness prints agreement with Claude's
reading (<run>.scores.json) when it exists; faithfulness prints the averages. Faithfulness
rebuilds the excerpts from data/processed with the run's chunking (by chunk ID when the report
has it, else by location). Design, calibration split and decision rule:
docs/design/judge-design.md. Needs Ollama with qwen3:8b; nothing else may use the GPU.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.application.answering import source_units  # noqa: E402
from ai_answerme.evaluation.answer_scores import load_scores, scores_path  # noqa: E402
from ai_answerme.evaluation.judge import (  # noqa: E402
    CORRECTNESS_PROMPTS,
    CORRECTNESS_SCHEMA,
    FAITHFULNESS_PROMPTS,
    FAITHFULNESS_SCHEMA,
    compare_with_reader,
    excerpt_index,
    excerpts_for_row,
    judge_correctness,
    judge_faithfulness,
    judge_rows,
)
from ai_answerme.evaluation.retrieval_eval import load_documents  # noqa: E402
from ai_answerme.generation.context import location  # noqa: E402
from ai_answerme.generation.llm import OllamaChat  # noqa: E402
from ai_answerme.retrieval.chunking import chunk_corpus  # noqa: E402

JUDGE_OPTIONS = {"num_ctx": 16384, "temperature": 0, "seed": 1, "num_predict": 1500}
THINK_NUM_PREDICT = 8000  # room for the reasoning before the JSON reply
PARTS = {
    "correctness": (CORRECTNESS_PROMPTS, CORRECTNESS_SCHEMA, "judge-correct-0.1"),
    "faithfulness": (FAITHFULNESS_PROMPTS, FAITHFULNESS_SCHEMA, "judge-faith-0.1"),
}


def _record_ids(path: Path) -> set[str]:
    return set(json.loads(path.read_text(encoding="utf-8"))["scores"])


def _excerpts(report: dict) -> dict[str, list[str]]:
    """Chunk ID and evidence location -> chunk text, rebuilt with the run's chunking."""
    docs = load_documents(PROJECT_ROOT / "data/processed")
    chunking = report["info"]["retrieval_config"]["chunking"]
    units = source_units(docs)
    pairs = []
    for chunk in chunk_corpus(docs, chunking):
        pairs.append((chunk.chunk_id, chunk.text))
        unit = units.get(chunk.source_id, "page")
        pairs.append((location(chunk.source_id, chunk.pages, unit), chunk.text))
    return excerpt_index(pairs)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path, help="generation report JSON")
    parser.add_argument("--part", default="correctness", choices=sorted(PARTS))
    parser.add_argument("--prompt", help="prompt version (default: the part's current one)")
    parser.add_argument("--model", default="qwen3:8b")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--only-records-in", type=Path, help="judge only these records")
    parser.add_argument("--skip-records-in", type=Path, help="do not judge these records")
    parser.add_argument("--limit", type=int, help="judge at most N records (a trial run)")
    parser.add_argument(
        "--think", action="store_true", help="let the judge model think before replying (slower)"
    )
    args = parser.parse_args()

    prompts, schema, default_version = PARTS[args.part]
    version = args.prompt or default_version
    if version not in prompts:
        parser.error(f"unknown {args.part} prompt {version}; known: {sorted(prompts)}")

    report = json.loads(args.run.read_text(encoding="utf-8"))
    rows = report["per_record"]
    select = {r["record_id"] for r in rows}
    if args.only_records_in:
        select &= _record_ids(args.only_records_in)
    if args.skip_records_in:
        select -= _record_ids(args.skip_records_in)
    if args.limit is not None:
        select = set(sorted(select)[: args.limit])

    out_path = args.run.with_name(args.run.name.removesuffix(".json") + ".judge.json")
    doc = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    doc.setdefault("note", "Answer judge (triage only; not a reading). judge-design.md")
    doc.setdefault("report", args.run.name)
    doc.setdefault("parts", {})
    options = {**JUDGE_OPTIONS, "num_predict": THINK_NUM_PREDICT} if args.think else JUDGE_OPTIONS
    judge = OllamaChat(args.model, args.base_url, options, think=args.think, format=schema)
    part = doc["parts"].setdefault(args.part, {"results": {}})
    part.update({"prompt_version": version, "model_info": judge.model_info()})
    part["options"] = options
    part["think"] = args.think

    if args.part == "correctness":

        def judge_one(row: dict) -> dict:
            return judge_correctness(judge, version, row)

    else:
        index = _excerpts(report)

        def judge_one(row: dict) -> dict:
            excerpts, notes = excerpts_for_row(row, index)
            return judge_faithfulness(judge, version, row, excerpts, notes)

    def save(record_id: str | None = None, result: dict | None = None) -> None:
        if record_id is not None:
            part["results"][record_id] = result
            detail = (
                result.get("code")
                or result.get("faithfulness")
                or result.get("reason")
                or result.get("error")
            )
            print(f"{record_id}: {result['status']} {detail}")
        part["updated"] = datetime.now(UTC).isoformat(timespec="seconds")
        out_path.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")

    part["results"].update(
        judge_rows(judge_one, version, rows, part["results"], select, on_result=save)
    )
    save()
    print(f"Judge results ({args.part}, {version}): {out_path}")

    chosen = {k: v for k, v in part["results"].items() if k in select}
    if args.part == "correctness" and scores_path(args.run).exists():
        c = compare_with_reader(chosen, load_scores(args.run)["scores"])
        kappa = None if c["kappa"] is None else round(c["kappa"], 2)
        print(
            f"Against Claude's reading: n {c['n']}, exact {c['exact']:.0%}, kappa {kappa}, "
            f"judge higher {c['judge_higher']}, lower {c['judge_lower']}, failed {c['failed']}"
        )
        for d in c["disagreements"]:
            print(f"  {d['record_id']}: Claude {d['reader']}, judge {d['judge']}")
    elif args.part == "faithfulness":
        judged = [r for r in chosen.values() if r.get("status") == "judged"]
        cites = [r["citation_support"] for r in judged if r["citation_support"] is not None]
        failed = sum(r.get("status") == "failed" for r in chosen.values())
        if judged:
            mean = statistics.mean(r["faithfulness"] for r in judged)
            cite = statistics.mean(cites) if cites else float("nan")
            print(
                f"Faithfulness: n {len(judged)}, mean {mean:.2f}, citation support {cite:.2f}"
                f", failed {failed}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
