import json

import pytest

from ai_answerme.evaluation.answer_scores import (
    ScoreError,
    accuracy_table,
    carry_over,
    format_table,
    load_scores,
    pending_review,
    scores_path,
)


def _row(rid, answer, done="stop", qtype="calculation", subject="os", route=None):
    return {
        "record_id": rid,
        "subject_id": subject,
        "question_type": qtype,
        "marks": 2,
        "answer": answer,
        "timing": {"done_reason": done},
        "key_points": ["kp"],
        "reference_answer": "ref",
        "route": route,
    }


def test_identical_answers_keep_their_score_whitespace_ignored():
    earlier = [_row("R1", "x = 3\n[S1]"), _row("R2", "old")]
    new = [_row("R1", "x = 3 [S1]"), _row("R2", "new text")]
    out = carry_over(new, [("run-a", earlier, {"R1": "C", "R2": "W"})])
    assert out["scores"] == {"R1": "C", "R2": None}
    assert out["carried_from"] == {"R1": "run-a"}


def test_cut_off_answers_are_t_even_if_text_matches():
    earlier = [_row("R1", "")]
    out = carry_over([_row("R1", "", done="length")], [("a", earlier, {"R1": "W"})])
    assert out["scores"] == {"R1": "T"}


def test_conflicting_earlier_scores_for_the_same_text_need_reading():
    rows = [_row("R1", "same")]
    out = carry_over(rows, [("a", rows, {"R1": "C"}), ("b", rows, {"R1": "P"})])
    assert out["scores"] == {"R1": None}


def test_tables_count_codes_and_leave_unscored_out_of_the_score():
    rows = [_row("R1", "a"), _row("R2", "b", qtype="explanation"), _row("R3", "c")]
    table = accuracy_table(rows, {"R1": "C", "R2": "P", "R3": None}, "question_type")
    all_row = table[0]
    assert all_row["group"] == "ALL"
    assert (all_row["n"], all_row["C"], all_row["P"], all_row["unscored"]) == (2, 1, 1, 1)
    assert all_row["score"] == 0.75
    assert "| calculation | 1 |" in format_table(table, "Type")


def test_pending_review_lists_only_unscored_answers():
    rows = [_row("R1", "a"), _row("R2", "b", route="worked")]
    text = pending_review(rows, {"R1": "C", "R2": None})
    assert "R2" in text and "route worked" in text and "R1" not in text


def test_unknown_codes_are_refused(tmp_path):
    report = tmp_path / "run.json"
    scores_path(report).write_text(json.dumps({"scores": {"R1": "Q"}}), encoding="utf-8")
    with pytest.raises(ScoreError):
        load_scores(report)


def test_pending_review_shows_missing_key_numbers():
    row = {**_row("R1", "payload 3980"), "key_points": ["Payload = 3976 bytes"]}
    assert "0/1; missing 3976" in pending_review([row], {"R1": None})


# ------------------------------------------------- retrieval vs answer (context_groups)


def _ev(*items):
    return [
        {"label": f"S{i}", "relevance": rel, "cited": cited}
        for i, (rel, cited) in enumerate(items, start=1)
    ]


def test_context_groups_place_the_first_answer_slide_and_its_citation():
    from ai_answerme.evaluation.answer_scores import context_groups

    top = {"A": 2, "B": 2, "C": 2, "D": 1, "E": None}
    rows = {
        "A": {"expected_abstain": False, "evidence": _ev((0, False), (2, True), (2, False))},
        "B": {
            "expected_abstain": False,
            "evidence": _ev((0, False), (1, True), (0, False), (2, False)),
        },
        "C": {"expected_abstain": False, "evidence": _ev((1, True), (0, False))},
        # a record labelled only with relevance-1 slides: those are its answer slides
        "D": {"expected_abstain": False, "evidence": _ev((0, False), (1, False))},
        "E": {"expected_abstain": True, "evidence": _ev((0, False))},
    }
    got = {rid: context_groups(row, top[rid]) for rid, row in rows.items()}
    assert got["A"] == {"context_position": "S1-S3", "answer_slide_cited": "cited"}
    assert got["B"] == {"context_position": "S4+", "answer_slide_cited": "not cited"}
    assert got["C"] == {
        "context_position": "not in context",
        "answer_slide_cited": "not in context",
    }
    assert got["D"] == {"context_position": "S1-S3", "answer_slide_cited": "not cited"}
    assert got["E"] == {"context_position": "no labels", "answer_slide_cited": "no labels"}


def test_any_cited_answer_slide_counts_as_cited():
    from ai_answerme.evaluation.answer_scores import context_groups

    row = {"expected_abstain": False, "evidence": _ev((2, False), (2, True))}
    assert context_groups(row, 2)["answer_slide_cited"] == "cited"


def test_top_relevance_comes_from_the_dataset_labels():
    from ai_answerme.evaluation.answer_scores import top_relevance

    records = [
        {"record_id": "A", "relevant_locations": [{"relevance": 1}, {"relevance": 2}]},
        {"record_id": "B", "relevant_locations": []},
    ]
    assert top_relevance(records) == {"A": 2, "B": None}
