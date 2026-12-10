"""Estimate a pre-answer abstention check from stored runs, without regenerating answers.

The check (generation/abstention_check.py) runs before the answer model, so its effect can
be estimated by running only the check:
- exam records of a scored generation run: if the check refuses, the answer becomes X
  (wrongly refused); otherwise the stored, scored answer stands;
- probes of an abstention-probe run: refused if the check refuses or the stored answer
  already refused (with the current refusal detector).

This assumes the answer model would answer exactly as in the stored run (true for runs made
with --cold at temperature 0). Confirm an adopted check end to end on validation.

    python scripts/estimate_abstention_check.py \
        --run reports/generation/<dev-run>.json --probes reports/abstention/<probe-run>.json \
        --check '{"prompt_version": "check-0.1"}'

Writes reports/abstention/<timestamp>-estimate-<check prompt>.{json,md}.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.application.answering import build_routed_answerer, load_config  # noqa: E402
from ai_answerme.evaluation.answer_scores import load_scores  # noqa: E402
from ai_answerme.evaluation.retrieval_eval import (  # noqa: E402
    build_query,
    load_documents,
    previous_parts,
)
from ai_answerme.generation.citations import is_insufficient  # noqa: E402


def _score(codes: list[str]) -> float:
    counts = Counter(codes)
    return round((counts["C"] + counts["P"] / 2) / len(codes), 4) if codes else 0.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True, help="scored generation run (.json)")
    parser.add_argument("--probes", type=Path, required=True, help="abstention probe run (.json)")
    parser.add_argument("--check", required=True, help="abstention_check block as JSON")
    args = parser.parse_args()

    run = json.loads(args.run.read_text(encoding="utf-8"))
    probe_run = json.loads(args.probes.read_text(encoding="utf-8"))
    scores = load_scores(args.run)["scores"]
    check = json.loads(args.check)
    config = {**load_config(PROJECT_ROOT / "configs/generation.json"), "abstention_check": check}
    docs = load_documents(PROJECT_ROOT / "data/processed")
    routed, info = build_routed_answerer(config, PROJECT_ROOT, docs)
    # Same rules and the same route configs (by version; files may have moved since).
    stored, current = run["config"]["routing"], config["routing"]
    versions = {n: r["config_version"] for n, r in run["info"]["routes"].items()}
    if (stored["default"], stored["rules"]) != (current["default"], current["rules"]) or (
        versions != {n: r["config_version"] for n, r in info["routes"].items()}
    ):
        raise SystemExit("the stored run must use the same routing as configs/generation.json")

    dataset = PROJECT_ROOT / "data/evaluation/datasets" / run["dataset"]["path"]
    records = {
        r["record_id"]: r
        for r in (json.loads(x) for x in dataset.read_text(encoding="utf-8").splitlines() if x)
    }
    query_cfg = info["retrieval_config"].get("query", {})
    include_ctx = query_cfg.get("include_parent_context", True)
    search_earlier = query_cfg.get("include_previous_parts", False)
    model_earlier = config.get("question", {}).get("include_previous_parts", search_earlier)
    earlier = previous_parts(list(records.values()))

    def verdict_for(question: str, search: str, subject: str):
        decision = routed.router.route(search)
        answerer = routed.answerers[decision.route]
        evidence = answerer._evidence(search, subject)
        return decision.route, evidence, answerer.checker.check(question, evidence)

    exam_rows = []
    for row in run["per_record"]:
        record = records[row["record_id"]]
        parts = earlier.get(record["record_id"])
        question = build_query(record, include_ctx, parts if model_earlier else None)
        search = build_query(record, include_ctx, parts if search_earlier else None)
        route, evidence, verdict = verdict_for(question, search, record["subject_id"])
        same = [e.location for e in evidence] == [e["location"] for e in row["evidence"]]
        old = scores.get(row["record_id"]) or "?"
        # A refusal is correct (C) for a record that should abstain, otherwise X.
        refused_code = "C" if record["verification"]["status"] == "insufficient_evidence" else "X"
        exam_rows.append(
            {
                "record_id": row["record_id"],
                "question_type": row["question_type"],
                "route": route,
                "same_evidence": same,
                "old_code": old,
                "new_code": old if verdict.covered else refused_code,
                "check": verdict.as_dict(),
            }
        )
        print(f"{row['record_id']:30} {old} -> {exam_rows[-1]['new_code']}  {verdict.reason}")

    probe_rows = []
    for row in probe_run["per_probe"]:
        route, evidence, verdict = verdict_for(row["question"], row["question"], row["subject_id"])
        before = is_insufficient(row["answer"])
        probe_rows.append(
            {
                "probe_id": row["probe_id"],
                "kind": row["kind"],
                "subject_id": row["subject_id"],
                "before": before,
                "after": before or not verdict.covered,
                "check": verdict.as_dict(),
            }
        )
        print(
            f"{row['probe_id']:16} before={before!s:5} check={verdict.covered!s:5} {verdict.reason}"
        )

    old_codes = [r["old_code"] for r in exam_rows]
    new_codes = [r["new_code"] for r in exam_rows]
    summary = {
        "exam": {
            "records": len(exam_rows),
            "score_before": _score(old_codes),
            "score_after": _score(new_codes),
            "codes_before": dict(Counter(old_codes)),
            "codes_after": dict(Counter(new_codes)),
            "check_refused": sum(not r["check"]["covered"] for r in exam_rows),
            "refused_by_old_code": dict(
                Counter(r["old_code"] for r in exam_rows if not r["check"]["covered"])
            ),
            "evidence_mismatches": sum(not r["same_evidence"] for r in exam_rows),
        },
        "probes": {
            "probes": len(probe_rows),
            "refused_before": sum(r["before"] for r in probe_rows),
            "refused_after": sum(r["after"] for r in probe_rows),
            "check_refused": sum(not r["check"]["covered"] for r in probe_rows),
        },
        "check_seconds_p50": sorted(r["check"]["seconds"] for r in exam_rows + probe_rows)[
            len(exam_rows + probe_rows) // 2
        ],
    }
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = PROJECT_ROOT / "reports/abstention"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{stamp}-estimate-{check['prompt_version']}"
    result = {
        "experiment_id": stamp,
        "check": check,
        "run": args.run.name,
        "probe_run": args.probes.name,
        "assumption": "stored answers are reproduced exactly (cold runs, temperature 0)",
        "summary": summary,
        "exam_rows": exam_rows,
        "probe_rows": probe_rows,
    }
    (out_dir / f"{stem}.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    lines = [
        f"# Abstention check estimate {stamp} ({check['prompt_version']})",
        "",
        f"- Exam run `{args.run.name}`, probe run `{args.probes.name}`.",
        "- Estimate: stored answers stand unless the check refuses (then X). Claude's scores.",
        "",
        "```json",
        json.dumps(summary, indent=2),
        "```",
        "",
        "## Exam records the check refused",
        "",
    ]
    for r in exam_rows:
        if not r["check"]["covered"]:
            c = r["check"]
            lines.append(
                f"- {r['record_id']} ({r['question_type']}, was {r['old_code']}): "
                f"topic {c['topic']!r}; {c['reason']}; quote {c['quote']!r}"
            )
    lines += ["", "## Probes", ""]
    for r in probe_rows:
        c = r["check"]
        lines.append(
            f"- {r['probe_id']} ({r['kind']}): before {'refused' if r['before'] else 'ANSWERED'}, "
            f"after {'refused' if r['after'] else 'ANSWERED'}; topic {c['topic']!r}; {c['reason']}"
        )
    (out_dir / f"{stem}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Report: {out_dir / f'{stem}.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
