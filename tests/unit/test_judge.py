"""Answer judge, correctness part (docs/design/judge-design.md §2a), with fake models."""

from __future__ import annotations

import json

import pytest

from ai_answerme.evaluation.judge import (
    CORRECTNESS_PROMPTS,
    JudgeError,
    correctness_messages,
    derive_code,
    judge_correctness,
    parse_correctness,
    parse_key_points,
)
from ai_answerme.generation.llm import GenerationResult, OllamaChat
from tests.unit.test_llm_client import _fake_server, _reply

VERSION = "judge-correct-0.1"


def _row(**fields) -> dict:
    row = {
        "record_id": "R1",
        "question": "Calculate the size of the root page table.",
        "marks": 4,
        "reference_answer": "2^20 pages; user table 2 MB; 256 root entries; 512 bytes.",
        "key_points": [
            "2^20 pages (1)",
            "User page table = 2 MB (1)",
            "256 root entries (1)",
            "Root page table = 512 bytes (1)",
        ],
        "answer": "The root page table is 512 bytes [S1].",
        "expected_abstain": False,
        "abstained": False,
        "timing": {"done_reason": "stop"},
    }
    row.update(fields)
    return row


class FakeJudge:
    def __init__(self, reply: str):
        self.reply = reply
        self.messages = None

    def generate(self, messages):
        self.messages = messages
        return GenerationResult(self.reply, {"total_seconds": 1.0})

    def model_info(self):
        return {"model": "fake"}


def _verdicts(*v):
    return json.dumps(
        {"points": [{"point": i + 1, "verdict": x, "evidence": "..."} for i, x in enumerate(v)]}
    )


# --- structured output in the client ----------------------------------------------------


def test_ollama_chat_sends_a_format_schema_only_when_given(monkeypatch):
    requests = _fake_server(monkeypatch, [_reply("{}"), _reply("hi")])
    schema = {"type": "object"}
    OllamaChat("m", format=schema).generate([{"role": "user", "content": "q"}])
    OllamaChat("m").generate([{"role": "user", "content": "q"}])
    assert requests[0]["format"] == schema
    assert "format" not in requests[1]


# --- key points and the derivation rule -------------------------------------------------


def test_key_point_weights_are_parsed():
    assert parse_key_points(["2^20 pages (1)", "Agree (0.5)", "No weight here"]) == [
        ("2^20 pages", 1.0),
        ("Agree", 0.5),
        ("No weight here", None),
    ]


@pytest.mark.parametrize(
    ("verdicts", "weights", "marks", "code"),
    [
        (["present", "present"], [1, 1], 2, "C"),
        # a minor partial point (weight 1 of 4 or more marks) still counts as C
        (["present", "present", "present", "partial"], [1, 1, 1, 1], 4, "C"),
        # a minor point missing is not C
        (["present", "present", "present", "absent"], [1, 1, 1, 1], 4, "P"),
        # a partial point worth 2 is not minor
        (["present", "partial"], [2, 2], 4, "P"),
        # partial on a 2-mark question is not minor
        (["present", "partial"], [1, 1], 2, "P"),
        # unknown weights or marks: no minor-point allowance
        (["present", "partial"], [None, None], None, "P"),
        (["partial", "absent"], [1, 1], 2, "P"),
        (["absent", "absent"], [1, 1], 2, "W"),
    ],
)
def test_derive_code(verdicts, weights, marks, code):
    assert derive_code(verdicts, weights, marks) == code


# --- prompt and parsing -----------------------------------------------------------------


def test_messages_number_the_points_and_quote_the_answer_as_data():
    points = [p for p, _ in parse_key_points(_row()["key_points"])]
    messages = correctness_messages(VERSION, _row(), points)
    system, user = messages[0]["content"], messages[1]["content"]
    assert "present" in system and "partial" in system and "absent" in system
    assert "1. 2^20 pages" in user and "4. Root page table = 512 bytes" in user
    assert "(4 marks)" in user
    assert "<answer>\nThe root page table is 512 bytes [S1].\n</answer>" in user
    with pytest.raises(ValueError, match="unknown judge prompt"):
        correctness_messages("judge-9", _row(), points)


def test_parse_correctness_validates_count_and_verdicts():
    assert parse_correctness(_verdicts("present", "absent"), 2) == [
        {"point": 1, "verdict": "present", "evidence": "..."},
        {"point": 2, "verdict": "absent", "evidence": "..."},
    ]
    with pytest.raises(JudgeError, match="expected 2"):
        parse_correctness(_verdicts("present"), 2)
    with pytest.raises(JudgeError, match="verdict"):
        parse_correctness(_verdicts("present", "maybe"), 2)
    with pytest.raises(JudgeError, match="JSON"):
        parse_correctness("not json", 2)


def test_points_are_matched_by_number_not_order():
    reply = json.dumps(
        {
            "points": [
                {"point": 2, "verdict": "absent", "evidence": ""},
                {"point": 1, "verdict": "present", "evidence": ""},
            ]
        }
    )
    assert [p["verdict"] for p in parse_correctness(reply, 2)] == ["present", "absent"]


# --- judging one report row -------------------------------------------------------------


def test_judge_correctness_derives_the_code():
    judge = FakeJudge(_verdicts("absent", "absent", "absent", "present"))
    result = judge_correctness(judge, VERSION, _row())
    assert result["status"] == "judged"
    assert result["code"] == "P"
    assert [p["verdict"] for p in result["points"]] == ["absent", "absent", "absent", "present"]
    assert result["points"][3]["key_point"] == "Root page table = 512 bytes"
    assert result["prompt_version"] == VERSION


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"expected_abstain": True}, "insufficient_evidence record"),
        ({"abstained": True}, "declined (X, scored by code)"),
        ({"timing": {"done_reason": "length"}}, "cut off (T, scored by code)"),
        ({"key_points": [], "reference_answer": None}, "no key points or reference answer"),
        ({"answer": ""}, "empty answer"),
    ],
)
def test_rows_scored_by_code_or_without_a_rubric_are_skipped(fields, reason):
    judge = FakeJudge("unused")
    result = judge_correctness(judge, VERSION, _row(**fields))
    assert result == {"status": "skipped", "reason": reason, "prompt_version": VERSION}
    assert judge.messages is None


def test_without_key_points_the_reference_answer_is_one_point():
    judge = FakeJudge(_verdicts("partial"))
    result = judge_correctness(judge, VERSION, _row(key_points=[]))
    assert result["code"] == "P"
    assert "1. The reference answer as a whole" in judge.messages[1]["content"]


def test_invalid_judge_output_is_recorded_as_a_failure_not_raised():
    result = judge_correctness(FakeJudge("garbage"), VERSION, _row())
    assert result["status"] == "failed" and "JSON" in result["error"]
    assert result["code"] is None


def test_prompt_versions_are_registered():
    assert VERSION in CORRECTNESS_PROMPTS
    assert "judge-correct-0.2" in CORRECTNESS_PROMPTS
    assert "judge-correct-0.3" in CORRECTNESS_PROMPTS


class SequenceJudge(FakeJudge):
    """Returns the given replies in turn."""

    def __init__(self, *replies: str):
        super().__init__(replies[0])
        self.replies, self.calls = list(replies), 0

    def generate(self, messages):
        self.messages = messages
        reply = self.replies[min(self.calls, len(self.replies) - 1)]
        self.calls += 1
        return GenerationResult(reply, {"total_seconds": 1.0})


def test_an_unusable_reply_is_retried_once_and_the_retry_recorded():
    judge = SequenceJudge("garbage", _verdicts("present", "present", "present", "present"))
    result = judge_correctness(judge, VERSION, _row())
    assert judge.calls == 2
    assert result["status"] == "judged" and result["code"] == "C"
    assert result["retried"] == "judge reply is not JSON: Expecting value: line 1 column 1 (char 0)"
    assert result["seconds"] == 2.0


def test_a_second_unusable_reply_is_a_failure():
    judge = SequenceJudge("garbage", "still garbage")
    result = judge_correctness(judge, VERSION, _row())
    assert judge.calls == 2
    assert result["status"] == "failed" and result["code"] is None


# --- a whole run and the comparison with a reader -----------------------------------------


def test_judge_rows_resumes_and_respects_the_selection():
    from ai_answerme.evaluation.judge import judge_rows

    rows = [_row(record_id="A"), _row(record_id="B"), _row(record_id="C")]
    judge = FakeJudge(_verdicts("present", "present", "present", "present"))
    done = {"A": {"status": "judged", "code": "W", "prompt_version": VERSION}}
    one = lambda row: judge_correctness(judge, VERSION, row)  # noqa: E731
    out = judge_rows(one, VERSION, rows, previous=done, select={"A", "B"})
    assert out["A"]["code"] == "W"  # kept from the previous pass, not judged again
    assert out["B"]["code"] == "C"
    assert "C" not in out  # not selected
    stale = {"A": {"status": "judged", "code": "W", "prompt_version": "judge-correct-0.0"}}
    assert judge_rows(one, VERSION, rows, previous=stale, select={"A"})["A"]["code"] == "C"


def test_compare_counts_only_answers_both_readers_judged():
    from ai_answerme.evaluation.judge import compare_with_reader

    judged = {
        "A": {"status": "judged", "code": "C"},
        "B": {"status": "judged", "code": "C"},  # judge more lenient than the reader
        "C": {"status": "judged", "code": "W"},  # judge stricter
        "D": {"status": "skipped", "reason": "cut off (T, scored by code)"},
        "E": {"status": "failed", "code": None},
        "F": {"status": "judged", "code": "P"},  # the reader has no code for F
    }
    reader = {"A": "C", "B": "P", "C": "P", "D": "T", "E": "C", "G": "W"}
    result = compare_with_reader(judged, reader)
    assert result["n"] == 3
    assert result["exact"] == 1 / 3
    assert result["judge_higher"] == 1 and result["judge_lower"] == 1
    assert result["failed"] == 1
    assert [d["record_id"] for d in result["disagreements"]] == ["B", "C"]


# --- tuning pool (judge-design.md §5) ------------------------------------------------------


def _run(name, answers, codes):
    rows = [
        _row(record_id=rid, answer=text, expected_abstain=(rid == "ABST"))
        for rid, text in answers.items()
    ]
    return (name, rows, codes)


def test_pool_has_one_answer_per_record_and_the_quota_per_code():
    from ai_answerme.evaluation.judge import build_pool

    runs = [
        _run(
            "r1",
            {"A": "a1", "B": "b1", "C": "c1", "D": "d1", "ABST": "x"},
            {"A": "C", "B": "P", "C": "W", "D": "T", "ABST": "C"},
        ),
        _run(
            "r2",
            {"A": "a2", "B": "b1", "C": "c2", "E": "e2"},
            {"A": "W", "B": "P", "C": "C", "E": "X"},
        ),
    ]
    pool = build_pool(runs, {"C": 1, "P": 1, "W": 1}, seed=7)
    ids = [p["record_id"] for p in pool]
    assert len(ids) == len(set(ids)) == 3  # one answer per record
    assert sorted(p["code"] for p in pool) == ["C", "P", "W"]
    assert {p["record_id"] for p in pool} <= {"A", "B", "C"}  # no T, X or abstention record
    assert all(p["row"]["source_run"] in ("r1", "r2") for p in pool)
    assert pool == build_pool(runs, {"C": 1, "P": 1, "W": 1}, seed=7)  # repeatable


def test_identical_answers_with_conflicting_codes_are_left_out():
    from ai_answerme.evaluation.judge import build_pool, pool_items

    runs = [
        _run("r1", {"A": "same text"}, {"A": "C"}),
        _run("r2", {"A": "same  text"}, {"A": "P"}),  # same answer (whitespace), other code
        _run("r3", {"B": "b"}, {"B": "W"}),
    ]
    assert [i["record_id"] for i in pool_items(runs)] == ["B"]
    with pytest.raises(ValueError, match="quota"):
        build_pool(runs, {"C": 1}, seed=1)


def test_the_retry_tells_the_judge_what_was_wrong():
    judge = SequenceJudge("garbage", _verdicts("present", "present", "present", "present"))
    judge_correctness(judge, VERSION, _row())
    assert judge.messages[-2] == {"role": "assistant", "content": "garbage"}
    assert judge.messages[-1]["role"] == "user"
    assert "not JSON" in judge.messages[-1]["content"]
    assert "exactly 4 entries" in judge.messages[-1]["content"]


def _quoted(*pairs):
    return json.dumps(
        {
            "points": [
                {"point": i + 1, "verdict": v, "evidence": e} for i, (v, e) in enumerate(pairs)
            ]
        }
    )


def test_from_0_3_a_credited_point_needs_evidence_quoted_from_the_answer():
    answer = "There are 2^20 pages, so  the User page table is 2 MB [S1]."
    reply = _quoted(
        ("present", "there are 2^20 pages"),  # case and spacing differ: still a quote
        ("present", "the user page table is 2 MB"),  # whitespace inside differs
        ("present", "256 root entries"),  # not in the answer
        ("absent", ""),
    )
    result = judge_correctness(FakeJudge(reply), "judge-correct-0.3", _row(answer=answer))
    verdicts = [p["verdict"] for p in result["points"]]
    assert verdicts == ["present", "present", "absent", "absent"]
    assert result["points"][2]["unquoted"] is True
    assert result["code"] == "P"


def test_before_0_3_unquoted_evidence_is_not_checked():
    reply = _quoted(("present", "x"), ("present", "y"), ("present", "z"), ("present", "w"))
    result = judge_correctness(FakeJudge(reply), VERSION, _row())
    assert result["code"] == "C"


def test_0_4_is_the_0_2_prompt_without_the_quote_check():
    # judge-correct-0.4 is run with thinking on (judge-design.md §8); only the mode differs.
    assert CORRECTNESS_PROMPTS["judge-correct-0.4"] == CORRECTNESS_PROMPTS["judge-correct-0.2"]
    reply = _quoted(("present", "x"), ("present", "y"), ("present", "z"), ("present", "w"))
    result = judge_correctness(FakeJudge(reply), "judge-correct-0.4", _row())
    assert result["code"] == "C"
