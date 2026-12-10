"""Reviewer scores for generated answers, carried across runs, and accuracy tables.

A reviewer reads each answer against the key points and reference answer and gives one code:

    C correct, P partial, W wrong, X abstained although the notes support an answer,
    T cut off (done_reason "length": the answer hit the output limit).

Boundary rules from the owner calibration (evaluation-framework.md §4a, 2026-12-10): P, not W,
when the method or a key point is right; C, not P, for thin elaboration or a minor omission.

Scores are a reading, not a calibrated rubric (evaluation-framework.md); the file records who
scored. They are stored next to a run's report as ``<stem>.scores.json``:

    {"scorer": "claude", "scale": "C/P/W/X/T", "scores": {"<record_id>": "C", ...},
     "carried_from": {"<record_id>": "<stem of the run the score came from>"}}

With cold-model runs (scripts/eval_generation.py --cold) answers are repeatable, so an answer
whose text equals an already scored answer of the same record gets the same score: only the
changed answers need reading. Score = (C + P/2) / n.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from ai_answerme.evaluation.numeric_check import check

CODES = ("C", "P", "W", "X", "T")


class ScoreError(ValueError):
    pass


def _norm(text: str) -> str:
    return " ".join(text.split())


def scores_path(report_json: Path) -> Path:
    return report_json.with_name(report_json.name.removesuffix(".json") + ".scores.json")


def load_scores(report_json: Path) -> dict:
    path = scores_path(report_json)
    data = json.loads(path.read_text(encoding="utf-8"))
    bad = {k: v for k, v in data["scores"].items() if v is not None and v not in CODES}
    if bad:
        raise ScoreError(f"{path.name}: unknown codes {bad}")
    return data


def carry_over(rows: list[dict], scored_runs: list[tuple[str, list[dict], dict]]) -> dict:
    """Scores for ``rows`` (a run's per_record) from earlier scored runs.

    ``scored_runs`` is a list of (stem, per_record, scores). An answer cut off at the output
    limit is T. Otherwise a record gets the score of an earlier answer with the same text;
    if earlier runs disagree on that text, or there is none, the score is None (to read)."""
    scores: dict[str, str | None] = {}
    carried: dict[str, str] = {}
    for row in rows:
        rid = row["record_id"]
        if row["timing"].get("done_reason") == "length":
            scores[rid] = "T"
            continue
        found = {}
        for stem, earlier, earlier_scores in scored_runs:
            match = next((r for r in earlier if r["record_id"] == rid), None)
            score = earlier_scores.get(rid)
            if match and score and _norm(match["answer"]) == _norm(row["answer"]):
                found.setdefault(score, stem)
        if len(found) == 1:
            ((score, stem),) = found.items()
            scores[rid], carried[rid] = score, stem
        else:
            scores[rid] = None
    return {"scores": scores, "carried_from": carried}


def pending_review(rows: list[dict], scores: dict) -> str:
    """Markdown listing the answers that still need a score."""
    out = []
    for row in rows:
        if scores.get(row["record_id"]) is not None:
            continue
        numeric = check(row["key_points"], row["answer"] or "")
        hint = (
            f"**Key numbers in the answer (hint only):** {len(numeric.found)}"
            f"/{len(numeric.expected)}"
            + (f"; missing {', '.join(numeric.missing)}" if numeric.missing else "")
            if numeric.expected
            else ""
        )
        out += [
            f"## {row['record_id']} ({row['question_type']}, marks {row['marks']}"
            f"{', route ' + row['route'] if row.get('route') else ''})",
            "",
            "**Key points:** " + "; ".join(row["key_points"]),
            "",
            "**Reference:** " + (row.get("reference_answer") or "(none)").replace("\n", " "),
            "",
            "**Answer:**",
            "",
            row["answer"] or "(empty)",
            "",
            *([hint, ""] if hint else []),
        ]
    return "\n".join(out)


def accuracy_table(rows: list[dict], scores: dict, by: str) -> list[dict]:
    """Per-group counts and score; ``by`` is a per_record field (subject_id, question_type,
    route). Unscored records are counted separately and left out of the score."""
    groups: dict[str, Counter] = {}
    for row in rows:
        code = scores.get(row["record_id"]) or "?"
        for key in (str(row.get(by)), "ALL"):
            groups.setdefault(key, Counter())[code] += 1
    table = []
    for key in sorted(groups, key=lambda k: (k != "ALL", k)):
        c = groups[key]
        n = sum(c[k] for k in CODES)
        table.append(
            {
                "group": key,
                "n": n,
                **{k: c[k] for k in CODES},
                "unscored": c["?"],
                "score": round((c["C"] + c["P"] / 2) / n, 3) if n else None,
            }
        )
    return table


def format_table(table: list[dict], title: str) -> str:
    lines = [f"| {title} | n | C | P | W | X | T | unscored | score |", "|---" * 9 + "|"]
    for t in table:
        score = f"{t['score']:.0%}" if t["score"] is not None else "-"
        lines.append(
            f"| {t['group']} | {t['n']} | "
            + " | ".join(str(t[k]) for k in CODES)
            + f" | {t['unscored']} | {score} |"
        )
    return "\n".join(lines)
