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
