"""Generation evaluation: run the answer pipeline on a dataset split and score what can be
scored automatically. Correctness, completeness and faithfulness need a human rubric
(evaluation-framework.md), so the report puts each generated answer next to the reference
answer and writes a blank rubric sheet for the reviewer.

Automatic measures (per record, then averaged):
- abstention: did the model answer "INSUFFICIENT EVIDENCE" (first line), compared with the
  record's status (`insufficient_evidence` = should abstain).
- citation validity: share of cited labels that were actually supplied.
- cited answer: a non-abstaining answer cites at least one excerpt.
- cited-relevant precision: share of cited excerpts on a labelled relevant page (page-level
  proxy for citation support; a human still checks that the cited text supports the claim).
- context recall: share of required pages present in the supplied evidence (a retrieval
  ceiling for the answer).
"""

from __future__ import annotations

import csv
import hashlib
import json
import platform
import statistics
from datetime import datetime
from pathlib import Path

from ai_answerme.domain.evaluation import HELD_OUT_SPLITS
from ai_answerme.evaluation.oracle import OracleRetriever
from ai_answerme.evaluation.retrieval_eval import (
    HeldOutSplitError,
    build_query,
    previous_parts,
)
from ai_answerme.evaluation.retrieval_metrics import (
    chunk_relevance,
    labels_from_record,
    required_pages,
)

RUBRIC_FIELDS = [
    "correctness",
    "completeness",
    "faithfulness",
    "citation_support",
    "syllabus_alignment",
    "clarity",
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _record_row(record: dict, answer, question: str) -> dict:
    labels = labels_from_record(record)
    required = required_pages(labels)
    supplied = {(e.source_id, p) for e in answer.evidence for p in e.pages}
    cited = answer.cited_evidence
    expected_abstain = record["verification"]["status"] == "insufficient_evidence"
    n_cites = len(answer.cited_labels) + len(answer.invalid_labels)
    cited_rel = [chunk_relevance(e.source_id, e.pages, labels) for e in cited]
    return {
        "record_id": record["record_id"],
        "subject_id": record["subject_id"],
        "question_type": record["question_type"],
        "marks": record["question"]["marks"],
        "question": question,
        "status": record["verification"]["status"],
        "expected_abstain": expected_abstain,
        "abstained": answer.insufficient_evidence,
        "evidence_coverage": answer.evidence_coverage,
        "answer": answer.text,
        "cited_labels": answer.cited_labels,
        "invalid_labels": answer.invalid_labels,
        "evidence": [
            {
                "label": e.label,
                "chunk_id": e.chunk_id,
                "location": e.location,
                "relevance": chunk_relevance(e.source_id, e.pages, labels),
                "cited": e.label in answer.cited_labels,
            }
            for e in answer.evidence
        ],
        "metrics": {
            "citation_validity": (len(answer.cited_labels) / n_cites) if n_cites else None,
            "has_citation": bool(answer.cited_labels),
            "cited_relevant_precision": (sum(1 for r in cited_rel if r > 0) / len(cited_rel))
            if cited_rel
            else None,
            "context_recall": (len(required & supplied) / len(required)) if required else None,
        },
        "timing": answer.timing,
        "route": answer.route,
        "tool_calls": answer.tool_calls,
        "route_rule": answer.route_rule,
        "abstention_check": answer.abstention_check,
        "refusal_retry": answer.refusal_retry,
        "cutoff_rescue": answer.cutoff_rescue,
        "reference_answer": (record.get("reference_answer") or {}).get("text"),
        "key_points": [k["point"] for k in record["key_points"]],
    }


def _mean(values) -> float | None:
    vals = [float(v) for v in values if v is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


def _p50(values) -> float | None:
    vals = [v for v in values if v is not None]
    return round(statistics.median(vals), 3) if vals else None


def summarise(rows: list[dict]) -> dict:
    answerable = [r for r in rows if not r["expected_abstain"]]
    unanswerable = [r for r in rows if r["expected_abstain"]]
    answered = [r for r in answerable if not r["abstained"]]
    return {
        "records": len(rows),
        "abstention": {
            "correct_abstentions": sum(r["abstained"] for r in unanswerable),
            "expected_abstentions": len(unanswerable),
            "false_abstentions": sum(r["abstained"] for r in answerable),
            "answerable": len(answerable),
        },
        "citation_validity": _mean(r["metrics"]["citation_validity"] for r in rows),
        "answers_with_citation": _mean(r["metrics"]["has_citation"] for r in answered),
        "answers_with_invalid_citation": sum(bool(r["invalid_labels"]) for r in rows),
        "cited_relevant_precision": _mean(
            r["metrics"]["cited_relevant_precision"] for r in answered
        ),
        "context_recall": _mean(r["metrics"]["context_recall"] for r in answerable),
        "latency": {
            "retrieval_ms_p50": _p50([r["timing"].get("retrieval_ms") for r in rows]),
            "ttft_seconds_p50": _p50([r["timing"].get("ttft_seconds") for r in rows]),
            "load_seconds_p50": _p50([r["timing"].get("load_seconds") for r in rows]),
            "total_seconds_p50": _p50([r["timing"].get("total_seconds") for r in rows]),
            "total_seconds_max": max(
                (r["timing"].get("total_seconds") or 0 for r in rows), default=None
            ),
            "tokens_per_second_p50": _p50([r["timing"].get("tokens_per_second") for r in rows]),
            "prompt_tokens_p50": _p50([r["timing"].get("prompt_tokens") for r in rows]),
            "output_tokens_p50": _p50([r["timing"].get("output_tokens") for r in rows]),
        },
        "coverage": {
            v: sum(r.get("evidence_coverage") == v for r in rows)
            for v in ("complete", "partial", "none", None)
        },
        "truncated_answers": sum(r["timing"].get("done_reason") == "length" for r in rows),
        **({"routes": _route_summary(rows)} if any(r.get("route") for r in rows) else {}),
        **({"tool_use": _tool_summary(rows)} if any(r.get("tool_calls") for r in rows) else {}),
    }


def _tool_summary(rows: list[dict]) -> dict:
    calls = [c for r in rows for c in r.get("tool_calls") or []]
    return {
        "answers_using_tools": sum(bool(r.get("tool_calls")) for r in rows),
        "calls": len(calls),
        "refused_calls": sum(c.get("error") is not None for c in calls),
    }


def _tool_lines(row: dict) -> list[str]:
    calls = row.get("tool_calls") or []
    if not calls:
        return []
    shown = "; ".join(
        f"`{(c.get('arguments') or {}).get('expression', c.get('arguments'))}` = "
        f"{c['result'] if c.get('error') is None else 'refused: ' + str(c['error'])}"
        for c in calls
    )
    return ["", f"**Tool calls ({len(calls)}):** {shown}"]


def _route_label(row: dict) -> str:
    return f", route {row['route']} ({row['route_rule']})" if row.get("route") else ""


def _route_summary(rows: list[dict]) -> dict:
    out = {}
    for route in sorted({r["route"] for r in rows}):
        sub = [r for r in rows if r["route"] == route]
        out[route] = {
            "records": len(sub),
            "total_seconds_p50": _p50([r["timing"].get("total_seconds") for r in sub]),
            "truncated_answers": sum(r["timing"].get("done_reason") == "length" for r in sub),
        }
    return out


def run_generation_eval(
    config: dict,
    answerer,  # application.answering.QuestionAnswerer (or any .answer(q, subject, marks))
    dataset: Path,
    split: str | None = None,
    allow_test: bool = False,
    info: dict | None = None,
    record_ids: set[str] | None = None,
) -> dict:
    """``record_ids`` runs only those records of the split. Earlier parts still come from the
    whole dataset file, so the selected questions are the same as in a full run."""
    split = split or config["evaluation"]["split"]
    if split in HELD_OUT_SPLITS and not allow_test:
        raise HeldOutSplitError(
            f"the {split} split is held out; pass allow_test only for final runs"
        )
    query_cfg = (info or {}).get("retrieval_config", {}).get("query", {})
    include_ctx = query_cfg.get("include_parent_context", True)
    records = [
        json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines() if line
    ]
    earlier = previous_parts(records)
    search_earlier = query_cfg.get("include_previous_parts", False)  # retrieval config
    model_earlier = config.get("question", {}).get("include_previous_parts", search_earlier)
    records = [r for r in records if r["dataset_split"] == split]
    if record_ids is not None:
        missing = sorted(set(record_ids) - {r["record_id"] for r in records})
        if missing:
            raise ValueError(f"records not in the {split} split: {missing}")
        records = [r for r in records if r["record_id"] in record_ids]
    rows = []
    oracle = isinstance(getattr(answerer, "retriever", None), OracleRetriever)
    for record in records:
        if oracle:
            answerer.retriever.labels = labels_from_record(record)
        parts = earlier.get(record["record_id"])
        question = build_query(record, include_ctx, parts if model_earlier else None)
        search = build_query(record, include_ctx, parts if search_earlier else None)
        answer = answerer.answer(
            question, record["subject_id"], record["question"]["marks"], retrieval_query=search
        )
        row = _record_row(record, answer, question)
        row["retrieval_query"] = search
        row["query_expansion"] = answer.query_expansion
        rows.append(row)
    return {
        "experiment_id": datetime.now().strftime("%Y%m%d-%H%M%S"),
        "config": config,
        "split": split,
        "oracle_context": oracle,
        **({"record_filter": sorted(record_ids)} if record_ids is not None else {}),
        "dataset": {"path": dataset.name, "sha256": _sha256(dataset)},
        "info": info or {},
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "summary": summarise(rows),
        "per_record": rows,
    }


def write_report(result: dict, reports_dir: Path) -> Path:
    reports_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{result['experiment_id']}-{result['config']['config_version']}"
    if result.get("oracle_context"):
        stem += "-oracle"
    (reports_dir / f"{stem}.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    with (reports_dir / f"{stem}.rubric.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["record_id", "abstained", *RUBRIC_FIELDS, "reviewer_notes"])
        for row in result["per_record"]:
            writer.writerow([row["record_id"], row["abstained"], *[""] * len(RUBRIC_FIELDS), ""])

    s = result["summary"]
    ab = s["abstention"]
    lines = [
        f"# Generation evaluation {result['config']['config_version']}",
        "",
        f"- Experiment: `{result['experiment_id']}`; split `{result['split']}`; "
        f"dataset `{result['dataset']['path']}` (sha256 {result['dataset']['sha256'][:12]})",
        f"- Model: `{result['info'].get('model_info') or result['info'].get('routes', {})}`",
        f"- Ollama settings (from the shell that ran the evaluation): "
        f"`{result['info'].get('ollama_env') or 'defaults'}`",
        *(
            [f"- Routing: `{result['config']['routing']}`"]
            if "routing" in result["config"]
            else [
                f"- Prompt: `{result['config']['prompt_version']}`; "
                f"context {result['config']['context']}"
            ]
        ),
        *(
            [
                "- **Cold model:** the answer model was loaded fresh for each question, so "
                "answers are repeatable (no prompt-cache reuse). Latency includes about "
                "`load_seconds` per question."
            ]
            if result["info"].get("cold_model")
            else []
        ),
        *(
            [
                "- **Oracle context (diagnostic):** the model was given the labelled relevant "
                "pages, not retrieved evidence. Not a result of the answering system."
            ]
            if result.get("oracle_context")
            else []
        ),
        "- Automatic measures only. Score answers with the rubric sheet "
        f"`{stem}.rubric.csv` (0-2 each: {', '.join(RUBRIC_FIELDS)}).",
        "",
        "## Summary",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Records | {s['records']} |",
        f"| Correct abstentions | {ab['correct_abstentions']} / {ab['expected_abstentions']} |",
        f"| False abstentions (answerable) | {ab['false_abstentions']} / {ab['answerable']} |",
        f"| Citation validity | {s['citation_validity']} |",
        f"| Answers with a citation | {s['answers_with_citation']} |",
        f"| Answers with an invalid citation | {s['answers_with_invalid_citation']} |",
        f"| Cited-relevant precision (page labels) | {s['cited_relevant_precision']} |",
        f"| Context recall (required pages supplied) | {s['context_recall']} |",
        f"| Evidence coverage (model's own rating) | {s['coverage']} |",
        f"| Truncated answers | {s['truncated_answers']} |",
        f"| Latency | {s['latency']} |",
        *([f"| Routes | {s['routes']} |"] if "routes" in s else []),
        *([f"| Tool use | {s['tool_use']} |"] if "tool_use" in s else []),
        "",
        "## Answers",
    ]
    for row in result["per_record"]:
        flags = []
        if row["abstained"] != row["expected_abstain"]:
            flags.append("ABSTENTION MISMATCH")
        if row["invalid_labels"]:
            flags.append(f"INVALID CITATIONS {row['invalid_labels']}")
        if not row["abstained"] and not row["cited_labels"]:
            flags.append("NO CITATION")
        evidence = "; ".join(
            f"{e['label']}{'*' if e['cited'] else ''} {e['location']} (rel {e['relevance']})"
            for e in row["evidence"]
        )
        lines += [
            "",
            f"### {row['record_id']} ({row['question_type']}, marks {row['marks']}, "
            f"status {row['status']}"
            f"{_route_label(row)})"
            f"{' — ' + ', '.join(flags) if flags else ''}",
            "",
            "**Question:** " + row["question"].replace("\n", " "),
            *(
                ["", "**Search expansion (search only):** " + row["query_expansion"]]
                if row.get("query_expansion")
                else []
            ),
            "",
            "**Generated answer:**",
            "",
            row["answer"],
            "",
            *_tool_lines(row),
            "",
            f"**Evidence supplied** (* = cited): {evidence}",
            "",
            f"**Measures:** {row['metrics']}; total {row['timing'].get('total_seconds')} s",
            "",
            "**Reference answer:** " + (row["reference_answer"] or "(none)").replace("\n", " "),
            "",
            "**Key points:** " + "; ".join(row["key_points"]),
        ]
    path = reports_dir / f"{stem}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
