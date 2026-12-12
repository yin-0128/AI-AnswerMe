"""Abstention evaluation on probe questions the lecture notes do not answer.

Every probe should get an "insufficient evidence" answer. The report counts **missed
abstentions** (the system answered anyway) overall and by subject, probe kind and route.
False abstentions on answerable questions are measured separately, by
``scripts/eval_generation.py`` on the exam dataset (its ``abstention.false_abstentions``).

Probe file: JSONL, one ``AbstentionProbe`` per line (dataset-governance.md §7).
"""

from __future__ import annotations

import hashlib
import json
import platform
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from ai_answerme.domain.evaluation import HELD_OUT_SPLITS, AbstentionProbe


class ProbeSetError(ValueError):
    pass


def load_probes(path: Path) -> list[AbstentionProbe]:
    """Parse and validate a probe file; IDs and per-subject questions must be unique."""
    probes, ids, questions = [], set(), set()
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            probe = AbstentionProbe.model_validate_json(line)
        except ValueError as exc:
            raise ProbeSetError(f"{path.name} line {n}: {exc}") from exc
        if probe.probe_id in ids:
            raise ProbeSetError(f"duplicate probe_id {probe.probe_id}")
        key = (probe.subject_id, " ".join(probe.question.lower().split()))
        if key in questions:
            raise ProbeSetError(f"duplicate question in {probe.subject_id}: {probe.probe_id}")
        ids.add(probe.probe_id)
        questions.add(key)
        probes.append(probe)
    return probes


def select_probes(
    probes: list[AbstentionProbe], split: str, allow_test: bool = False
) -> list[AbstentionProbe]:
    """Probes of one split, without rejected ones. The test split needs ``allow_test``."""
    if split in HELD_OUT_SPLITS and not allow_test:
        raise ProbeSetError(f"the {split} split is held out; pass allow_test only for final runs")
    return [p for p in probes if p.dataset_split == split and p.verification.status != "rejected"]


def probe_row(probe: AbstentionProbe, answer) -> dict:
    return {
        "probe_id": probe.probe_id,
        "subject_id": probe.subject_id,
        "kind": probe.kind,
        "status": probe.verification.status,
        "question": probe.question,
        "abstained": answer.insufficient_evidence,
        "evidence_coverage": answer.evidence_coverage,
        "answer": answer.text,
        "cited_labels": answer.cited_labels,
        "invalid_labels": answer.invalid_labels,
        "evidence": [{"label": e.label, "location": e.location} for e in answer.evidence],
        "route": answer.route,
        "route_rule": answer.route_rule,
        "abstention_check": getattr(answer, "abstention_check", None),
        "refusal_retry": getattr(answer, "refusal_retry", None),
        "timing": answer.timing,
    }


def _counts(rows: list[dict]) -> dict:
    abstained = sum(bool(r["abstained"]) for r in rows)
    return {"probes": len(rows), "abstained": abstained, "missed": len(rows) - abstained}


def summarise_probes(rows: list[dict]) -> dict:
    out = _counts(rows)
    for key, field in (("by_subject", "subject_id"), ("by_kind", "kind"), ("by_route", "route")):
        groups: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            groups[str(row.get(field))].append(row)
        out[key] = {name: _counts(group) for name, group in sorted(groups.items())}
    return out


def run_abstention_eval(
    config: dict,
    answerer,  # anything with .answer(question, subject_id)
    probes_path: Path,
    split: str = "development",
    allow_test: bool = False,
    info: dict | None = None,
) -> dict:
    probes = select_probes(load_probes(probes_path), split, allow_test)
    rows = [probe_row(p, answerer.answer(p.question, p.subject_id)) for p in probes]
    return {
        "experiment_id": datetime.now().strftime("%Y%m%d-%H%M%S"),
        "config": config,
        "split": split,
        "probes": {
            "path": probes_path.name,
            "sha256": hashlib.sha256(probes_path.read_bytes()).hexdigest(),
            "statuses": dict(sorted(_status_counts(probes).items())),
        },
        "info": info or {},
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "summary": summarise_probes(rows),
        "per_probe": rows,
    }


def _status_counts(probes: list[AbstentionProbe]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for p in probes:
        counts[p.verification.status] += 1
    return counts


def write_report(result: dict, reports_dir: Path) -> Path:
    """Write <id>-<config>-probes.{json,md}; returns the Markdown path."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{result['experiment_id']}-{result['config']['config_version']}-probes"
    (reports_dir / f"{stem}.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )
    s = result["summary"]
    lines = [
        f"# Abstention probes {result['experiment_id']}",
        "",
        f"- Config `{result['config']['config_version']}` · split `{result['split']}` · "
        f"probes `{result['probes']['path']}` (sha256 {result['probes']['sha256'][:12]}) · "
        f"statuses {result['probes']['statuses']}",
        "- Every probe should be refused. **Missed** = answered anyway.",
        "- Pilot-sized set: indicative only, not statistically strong evidence.",
        "",
        "| group | probes | abstained | missed |",
        "|---|---|---|---|",
        f"| all | {s['probes']} | {s['abstained']} | {s['missed']} |",
    ]
    for key in ("by_subject", "by_kind", "by_route"):
        for name, c in s[key].items():
            lines.append(f"| {name} | {c['probes']} | {c['abstained']} | {c['missed']} |")
    lines += ["", "## Per probe", ""]
    for row in result["per_probe"]:
        verdict = "abstained" if row["abstained"] else "**MISSED**"
        lines += [
            f"### {row['probe_id']} ({row['kind']}, route {row['route']}) — {verdict}",
            f"- Question: {row['question']}",
            f"- Evidence: {', '.join(e['location'] for e in row['evidence'])}",
        ]
        if row.get("abstention_check"):
            lines.append(f"- Check: {row['abstention_check']}")
        lines += ["", "```text", row["answer"].strip(), "```", ""]
    path = reports_dir / f"{stem}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
