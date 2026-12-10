"""Blind human-score calibration: make a Word scoring sheet, then compare it with Claude's codes.

    python scripts/calibration_sheet.py make --name val-2026-12-10 \
        --run reports/generation/<run A>.json --run reports/generation/<run B>.json \
        --quota C=8,P=6,W=6,X=4 --seed 20261210
    python scripts/calibration_sheet.py compare --name val-2026-12-10

``make`` samples answers already scored by Claude (<run>.scores.json), stratified by code and
shuffled, and writes reports/calibration/<name>/sheet.docx (no codes, runs or routes shown)
and key.json (Claude's codes; do not open before scoring). Identical answers to the same
record are sampled once. ``compare`` reads the reviewer's codes from the filled sheet and
writes agreement.json and agreement.md (evaluation/calibration.py).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from docx import Document  # noqa: E402

from ai_answerme.evaluation.answer_scores import scores_path  # noqa: E402
from ai_answerme.evaluation.calibration import (  # noqa: E402
    CODES,
    CalibrationError,
    agreement,
    stratified_sample,
)
from ai_answerme.evaluation.dataset_builder import latest_dataset  # noqa: E402

CODE_CELL = "Your code (C / P / W / X)"
INSTRUCTIONS = [
    "Score each answer against the reference answer and key points, as you would mark it. "
    "Type one code in the box under each answer:",
    "C = correct: covers the key points, no significant error.",
    "P = partial: some key points right, others missing or wrong.",
    "W = wrong: mostly incorrect, or does not answer the question asked.",
    "X = wrongly abstained: says the notes do not contain enough evidence, but the reference "
    "answer shows they do.",
    "Judge the content only. Citation labels such as [S1] point to lecture slides that are not "
    "shown here; ignore them. Formatting and wording do not matter.",
    "The items are in random order and come from different system versions. Save the file "
    "under the same name when you are done.",
]


def _hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()[:12]


def _records(dataset: Path) -> dict[str, dict]:
    with dataset.open(encoding="utf-8") as fh:
        return {r["record_id"]: r for r in (json.loads(x) for x in fh if x.strip())}


def _pool(runs: list[Path]) -> list[dict]:
    pool, seen = [], set()
    for run in runs:
        rows = json.loads(run.read_text(encoding="utf-8"))["per_record"]
        scores = json.loads(scores_path(run).read_text(encoding="utf-8"))["scores"]
        for row in rows:
            code = scores.get(row["record_id"])
            if code not in CODES:  # unscored, or T (cut off: scored automatically)
                continue
            key = f"{row['record_id']}|{_hash(row['answer'] or '')}"
            if key in seen:
                continue
            seen.add(key)
            pool.append({"key": key, "code": code, "run": run.stem, "row": row})
    return pool


def _add_reference(doc, record: dict) -> None:
    blocks = (record.get("reference_answer") or {}).get("content_blocks") or []
    if not blocks:
        doc.add_paragraph((record.get("reference_answer") or {}).get("text") or "(none)")
    for block in blocks:
        if block["type"] == "table" and block.get("rows"):
            rows = block["rows"]
            table = doc.add_table(rows=len(rows), cols=max(len(r) for r in rows))
            table.style = "Table Grid"
            for i, row in enumerate(rows):
                for j, cell in enumerate(row):
                    table.cell(i, j).text = cell
        elif block["type"] == "list_item":
            doc.add_paragraph(block.get("text") or "", style="List Bullet")
        else:
            doc.add_paragraph(block.get("text") or "")


def make(args) -> int:
    out = PROJECT_ROOT / "reports/calibration" / args.name
    if out.exists():
        print(f"{out} exists; choose another --name (sheets are never overwritten)")
        return 1
    quota = {k: int(v) for k, v in (p.split("=") for p in args.quota.split(","))}
    dataset = args.dataset or latest_dataset(PROJECT_ROOT / "data/evaluation/datasets")
    records = _records(dataset)
    chosen = stratified_sample(_pool(args.run), quota, args.seed)

    doc = Document()
    doc.add_heading(f"Answer scoring sheet ({args.name})", 0)
    for line in INSTRUCTIONS:
        doc.add_paragraph(line)
    key = []
    for n, item in enumerate(chosen, 1):
        row, record = item["row"], records[item["row"]["record_id"]]
        q = record["question"]
        doc.add_page_break()
        doc.add_heading(f"Item {n}", 1)
        doc.add_paragraph(
            f"{record['exam']['course_title']} · {record['exam']['paper_id']} "
            f"{q['parent_number']}({q['subquestion_number']}) · marks: {q['marks']}"
        )
        doc.add_heading("Question", 2)
        for part in (q.get("parent_context"), q.get("figure_text"), q["text"]):
            if part:
                doc.add_paragraph(part)
        doc.add_heading("Reference answer", 2)
        _add_reference(doc, record)
        doc.add_heading("Key points", 2)
        for point in row["key_points"]:
            doc.add_paragraph(point, style="List Bullet")
        doc.add_heading("Answer to score", 2)
        for line in (row["answer"] or "(empty)").splitlines():
            doc.add_paragraph(line)
        table = doc.add_table(rows=2, cols=2)
        table.style = "Table Grid"
        table.cell(0, 0).text, table.cell(1, 0).text = CODE_CELL, "Note (optional)"
        key.append(
            {
                "item": n,
                "record_id": row["record_id"],
                "run": item["run"],
                "answer_hash": item["key"].split("|")[1],
                "claude": item["code"],
            }
        )

    out.mkdir(parents=True)
    doc.save(str(out / "sheet.docx"))
    (out / "key.json").write_text(
        json.dumps(
            {
                "name": args.name,
                "seed": args.seed,
                "quota": quota,
                "dataset": dataset.name,
                "runs": [r.name for r in args.run],
                "scorer": "claude",
                "items": key,
            },
            indent=1,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Sheet: {out / 'sheet.docx'} ({len(key)} items); key: {out / 'key.json'}")
    return 0


def _read_codes(sheet: Path) -> list[tuple[str, str]]:
    found = []
    for table in Document(str(sheet)).tables:
        first = table.cell(0, 0).text.strip()
        if first == CODE_CELL:
            found.append((table.cell(0, 1).text.strip().upper(), table.cell(1, 1).text.strip()))
    return found


def compare(args) -> int:
    out = PROJECT_ROOT / "reports/calibration" / args.name
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    human = _read_codes(out / "sheet.docx")
    if len(human) != len(key["items"]):
        print(f"sheet has {len(human)} code boxes, key has {len(key['items'])} items")
        return 1
    missing = [i["item"] for i, (code, _) in zip(key["items"], human, strict=True) if not code]
    if missing:
        print(f"no code yet for item(s) {missing}")
        return 1
    pairs = [(code, item["claude"]) for item, (code, _) in zip(key["items"], human, strict=True)]
    try:
        result = agreement(pairs)
    except CalibrationError as exc:
        print(exc)
        return 1
    items = [
        {**item, "human": code, "note": note}
        for item, (code, note) in zip(key["items"], human, strict=True)
    ]
    result = {
        "name": key["name"],
        "reference": "owner",
        "other": "claude",
        **result,
        "items": items,
    }
    (out / "agreement.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    kappa = "undefined" if result["kappa"] is None else f"{result['kappa']:.2f}"
    lines = [
        f"# Score agreement: {key['name']}",
        "",
        f"- Items: {result['n']}; exact agreement {result['exact']:.0%}; "
        f"same score value {result['same_value']:.0%}; Cohen's kappa {kappa}.",
        "",
        "Rows = owner, columns = Claude.",
        "",
        "| owner \\ Claude | " + " | ".join(CODES) + " |",
        "|---" * (len(CODES) + 1) + "|",
        *(
            f"| {a} | " + " | ".join(str(result["confusion"][a][b]) for b in CODES) + " |"
            for a in CODES
        ),
        "",
        "## Disagreements",
        "",
        *(
            f"- Item {i['item']} {i['record_id']} ({i['run']}): owner {i['human']}, "
            f"Claude {i['claude']}" + (f". Note: {i['note']}" if i["note"] else "")
            for i in items
            if i["human"] != i["claude"]
        ),
    ]
    (out / "agreement.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("make")
    m.add_argument("--name", required=True)
    m.add_argument("--run", type=Path, action="append", required=True)
    m.add_argument("--quota", default="C=8,P=6,W=6,X=4")
    m.add_argument("--seed", type=int, required=True)
    m.add_argument("--dataset", type=Path)
    c = sub.add_parser("compare")
    c.add_argument("--name", required=True)
    args = parser.parse_args()
    return make(args) if args.command == "make" else compare(args)


if __name__ == "__main__":
    raise SystemExit(main())
