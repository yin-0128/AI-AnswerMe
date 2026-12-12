"""Carry reviewer scores into a generation run and print accuracy tables.

    python scripts/score_generation_run.py reports/generation/<run>.json \
        --from reports/generation/<scored run>.json [--from ...]

Writes (or updates) <run>.scores.json: answers identical to an already scored answer of the
same record get that score, answers cut off at the output limit get T, and scores already in
the file are never changed. Answers that still need reading go to <run>.to-score.md; fill
their codes (C/P/W/X/T) into the scores file and run again to print the tables.
The last two tables compare retrieval with the answer: where the first answer slide (a slide
with the record's top label relevance) sits in the model's context, and whether it was cited.
See src/ai_answerme/evaluation/answer_scores.py.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.evaluation.answer_scores import (  # noqa: E402
    accuracy_table,
    carry_over,
    context_groups,
    format_table,
    load_scores,
    pending_review,
    scores_path,
    top_relevance,
)

DATASETS = PROJECT_ROOT / "data" / "evaluation" / "datasets"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path, help="generation report JSON")
    parser.add_argument("--from", dest="sources", type=Path, action="append", default=[])
    parser.add_argument("--scorer", default="claude")
    args = parser.parse_args()

    report = json.loads(args.run.read_text(encoding="utf-8"))
    rows = report["per_record"]
    path = scores_path(args.run)
    existing = load_scores(args.run) if path.exists() else {"scores": {}, "carried_from": {}}
    sources = [
        (
            src.name.removesuffix(".json"),
            json.loads(src.read_text(encoding="utf-8"))["per_record"],
            load_scores(src)["scores"],
        )
        for src in args.sources
    ]
    carried = carry_over(rows, sources)
    scores = dict(carried["scores"])
    scores.update({k: v for k, v in existing["scores"].items() if v is not None})
    carried_from = {
        k: v for k, v in carried["carried_from"].items() if existing["scores"].get(k) is None
    }
    carried_from.update(existing.get("carried_from", {}))
    data = {
        "scorer": existing.get("scorer", args.scorer),
        "scale": "C/P/W/X/T",
        "scores": scores,
        "carried_from": carried_from,
    }
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")

    todo = [rid for rid, v in scores.items() if v is None]
    review = path.with_name(path.name.replace(".scores.json", ".to-score.md"))
    if todo:
        review.write_text(pending_review(rows, scores), encoding="utf-8")
    elif review.exists():
        review.unlink()
    print(f"Scores: {path}")
    print(
        f"  carried over {len(carried_from)}, cut off {sum(v == 'T' for v in scores.values())}"
        f", to read {len(todo)}" + (f" ({review.name})" if todo else "")
    )
    for field, title in (("subject_id", "Subject"), ("question_type", "Type"), ("route", "Route")):
        if field == "route" and not any(r.get("route") for r in rows):
            continue
        print()
        print(format_table(accuracy_table(rows, scores, field), title))

    dataset = DATASETS / report["dataset"]["path"]
    if not dataset.is_file():
        print(f"\n(retrieval vs answer tables skipped: {dataset} not found)")
        return 0
    records = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines()]
    top = top_relevance(records)
    grouped = [{**row, **context_groups(row, top.get(row["record_id"]))} for row in rows]
    for field, title in (
        ("context_position", "Answer slide in context"),
        ("answer_slide_cited", "Answer slide cited"),
    ):
        print()
        print(format_table(accuracy_table(grouped, scores, field), title))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
