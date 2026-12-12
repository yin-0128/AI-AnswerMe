"""Abstention probes: questions the notes do not answer (dataset-governance.md §7)."""

import json

import pytest
from pydantic import ValidationError

from ai_answerme.domain.evaluation import AbstentionProbe
from ai_answerme.evaluation.abstention import (
    ProbeSetError,
    load_probes,
    probe_row,
    select_probes,
    summarise_probes,
)


def _probe(**over) -> dict:
    base = {
        "schema_version": "abstention-probe/0.1",
        "probe_id": "ABST-OS-01",
        "subject_id": "operating_systems",
        "question": "Explain Peterson's algorithm.",
        "kind": "near_miss",
        "not_covered": "The notes cover semaphores and mutexes, not Peterson's algorithm.",
        "closest_notes": [{"source_id": "operating_systems:os_notes_04", "page": 17}],
        "dataset_split": "development",
        "verification": {"status": "needs_review", "reviewer": None, "date": None, "notes": None},
    }
    base.update(over)
    return base


def _write(tmp_path, probes):
    path = tmp_path / "probes.jsonl"
    path.write_text("\n".join(json.dumps(p) for p in probes) + "\n", encoding="utf-8")
    return path


def test_verified_probe_needs_reviewer_and_date():
    bad = _probe(verification={"status": "verified", "reviewer": None, "date": None})
    with pytest.raises(ValidationError):
        AbstentionProbe.model_validate(bad)
    ok = _probe(verification={"status": "verified", "reviewer": "owner", "date": "2026-12-10"})
    assert AbstentionProbe.model_validate(ok).verification.status == "verified"


def test_unknown_kind_is_rejected():
    with pytest.raises(ValidationError):
        AbstentionProbe.model_validate(_probe(kind="trick"))


def test_load_rejects_duplicate_ids(tmp_path):
    path = _write(tmp_path, [_probe(), _probe(question="Another question?")])
    with pytest.raises(ProbeSetError, match="duplicate probe_id"):
        load_probes(path)


def test_load_rejects_duplicate_questions_within_a_subject(tmp_path):
    path = _write(tmp_path, [_probe(), _probe(probe_id="ABST-OS-02")])
    with pytest.raises(ProbeSetError, match="duplicate question"):
        load_probes(path)


def test_select_holds_out_test_and_skips_rejected(tmp_path):
    probes = load_probes(
        _write(
            tmp_path,
            [
                _probe(),
                _probe(probe_id="ABST-OS-02", question="Q2?", dataset_split="test"),
                _probe(
                    probe_id="ABST-OS-03",
                    question="Q3?",
                    verification={"status": "rejected", "reviewer": "owner", "date": "2026-12-10"},
                ),
            ],
        )
    )
    assert [p.probe_id for p in select_probes(probes, "development")] == ["ABST-OS-01"]
    with pytest.raises(ProbeSetError, match="held out"):
        select_probes(probes, "test")
    assert [p.probe_id for p in select_probes(probes, "test", allow_test=True)] == ["ABST-OS-02"]
    with pytest.raises(ProbeSetError, match="holdout"):
        select_probes(probes, "holdout")


def test_summary_counts_missed_abstentions_by_subject_and_kind():
    probes = [
        AbstentionProbe.model_validate(_probe()),
        AbstentionProbe.model_validate(_probe(probe_id="ABST-OS-02", question="Q2?")),
        AbstentionProbe.model_validate(
            _probe(probe_id="ABST-OS-03", question="Q3?", kind="off_course")
        ),
    ]
    rows = [
        {
            "probe_id": "ABST-OS-01",
            "subject_id": "operating_systems",
            "kind": "near_miss",
            "abstained": True,
            "route": "fast",
        },
        {
            "probe_id": "ABST-OS-02",
            "subject_id": "operating_systems",
            "kind": "near_miss",
            "abstained": False,
            "route": "worked",
        },
        {
            "probe_id": "ABST-OS-03",
            "subject_id": "operating_systems",
            "kind": "off_course",
            "abstained": True,
            "route": "fast",
        },
    ]
    summary = summarise_probes(rows)
    assert summary["probes"] == 3
    assert summary["abstained"] == 2
    assert summary["missed"] == 1
    assert summary["by_kind"]["near_miss"] == {"probes": 2, "abstained": 1, "missed": 1}
    assert summary["by_subject"]["operating_systems"]["missed"] == 1
    assert summary["by_route"]["worked"] == {"probes": 1, "abstained": 0, "missed": 1}
    assert len(probes) == 3


def test_probe_row_records_what_the_answer_cited():
    class _Answer:
        insufficient_evidence = False
        evidence_coverage = None
        text = "Peterson's algorithm uses flags [S1]."
        cited_labels = ["S1"]
        invalid_labels = []
        evidence = []
        timing = {"total_seconds": 1.0}
        route = "fast"
        route_rule = None
        abstention_check = None

    probe = AbstentionProbe.model_validate(_probe())
    row = probe_row(probe, _Answer())
    assert row["abstained"] is False
    assert row["cited_labels"] == ["S1"]
    assert row["kind"] == "near_miss"
    assert row["route"] == "fast"
