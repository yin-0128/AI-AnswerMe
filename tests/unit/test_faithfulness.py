"""Answer judge, faithfulness part (docs/design/judge-design.md §2b), with fake models."""

from __future__ import annotations

import json

import pytest

from ai_answerme.evaluation.judge import (
    FAITHFULNESS_PROMPTS,
    MAX_CLAIMS,
    JudgeError,
    excerpt_index,
    excerpts_for_row,
    faithfulness_messages,
    judge_faithfulness,
    parse_support,
    split_claims,
)
from ai_answerme.generation.llm import GenerationResult

VERSION = "judge-faith-0.1"


class FakeJudge:
    def __init__(self, reply: str):
        self.reply = reply
        self.messages = None

    def generate(self, messages):
        self.messages = messages
        return GenerationResult(self.reply, {"total_seconds": 2.0})

    def model_info(self):
        return {"model": "fake"}


def _support(*verdicts):
    return json.dumps({"claims": [{"claim": i + 1, "verdict": v} for i, v in enumerate(verdicts)]})


# --- claims -----------------------------------------------------------------------------


def test_claims_are_sentences_and_bullets_with_their_labels():
    text = (
        "**Paging** removes external fragmentation [S1]. Each page maps to a frame [S1][S3].\n"
        "- The page table is kept in memory [S2].\n"
        "1. TLB hits avoid the extra access.\n"
        "**Answer:**\n"
        "The steps are as follows:\n"
        "Done."
    )
    claims = split_claims(text)
    assert [(c["text"], c["labels"]) for c in claims] == [
        ("Paging removes external fragmentation.", ["S1"]),
        ("Each page maps to a frame.", ["S1", "S3"]),
        ("The page table is kept in memory.", ["S2"]),
        ("TLB hits avoid the extra access.", []),
    ]  # headings and fragments under 3 words are not claims


def test_claims_keep_calculation_steps_and_decimals():
    claims = split_claims("Size = 2^20 × 2 bytes = 2 MB [S2]. The rate is 0.5 per second.")
    assert [c["text"] for c in claims] == [
        "Size = 2^20 × 2 bytes = 2 MB.",
        "The rate is 0.5 per second.",
    ]


def test_claims_are_capped():
    text = " ".join(f"Claim number {i} holds." for i in range(MAX_CLAIMS + 5))
    assert len(split_claims(text)) == MAX_CLAIMS


# --- excerpts ---------------------------------------------------------------------------


def test_excerpts_are_found_by_location_and_split_pages_are_joined():
    index = excerpt_index(
        [
            ("os:os_notes_02 slide 9", "PCB holds state."),
            ("os:os_notes_02 slide 12", "Part one."),
            ("os:os_notes_02 slide 12", "Part two."),
        ]
    )
    row = {
        "evidence": [
            {"label": "S1", "location": "os:os_notes_02 slide 9"},
            {"label": "S2", "location": "os:os_notes_02 slide 12"},
            {"label": "S3", "location": "os:os_notes_02 slide 99"},
        ]
    }
    excerpts, notes = excerpts_for_row(row, index)
    assert excerpts == {"S1": "PCB holds state.", "S2": "Part one.\n\nPart two."}
    assert notes == {"joined": ["S2"], "missing": ["S3"]}


# --- prompt, parsing and judging --------------------------------------------------------


def test_messages_list_excerpts_and_numbered_claims_with_labels():
    claims = [{"text": "A PCB holds state.", "labels": ["S1"]}, {"text": "X.", "labels": []}]
    messages = faithfulness_messages(VERSION, "What is a PCB?", claims, {"S1": "PCB text"})
    system, user = messages[0]["content"], messages[1]["content"]
    assert "supported" in system and "contradicted" in system
    assert "[S1]\nPCB text" in user
    assert "1. A PCB holds state. (cites S1)" in user
    assert "2. X. (cites none)" in user
    assert user.index("Question:") < user.index("Claims:")
    with pytest.raises(ValueError, match="unknown judge prompt"):
        faithfulness_messages("judge-faith-9", "q", claims, {})


def test_parse_support_validates():
    assert parse_support(_support("supported", "contradicted"), 2) == [
        "supported",
        "contradicted",
    ]
    with pytest.raises(JudgeError, match="expected 2"):
        parse_support(_support("supported"), 2)
    with pytest.raises(JudgeError, match="verdict"):
        parse_support(_support("supported", "maybe"), 2)


def _row(**fields):
    row = {
        "record_id": "R1",
        "question": "What is a PCB?",
        "answer": (
            "A PCB holds the process state [S1]. It is stored on disk [S1]. "
            "The OS creates it at process creation."
        ),
        "evidence": [{"label": "S1", "location": "os:n slide 9"}],
        "expected_abstain": False,
        "abstained": False,
        "timing": {"done_reason": "stop"},
    }
    row.update(fields)
    return row


def test_judge_faithfulness_scores_claims_and_citations():
    judge = FakeJudge(_support("supported", "contradicted", "not_supported"))
    result = judge_faithfulness(judge, VERSION, _row(), {"S1": "The PCB holds state."})
    assert result["status"] == "judged"
    assert result["claims_total"] == 3
    assert result["faithfulness"] == pytest.approx(1 / 3)
    assert result["citation_support"] == pytest.approx(1 / 2)  # 2 cited claims, 1 supported
    assert [c["text"] for c in result["unsupported"]] == [
        "It is stored on disk.",
        "The OS creates it at process creation.",
    ]


def test_answers_without_claims_or_scored_by_code_are_skipped():
    judge = FakeJudge("unused")
    assert judge_faithfulness(judge, VERSION, _row(abstained=True), {})["status"] == "skipped"
    assert judge_faithfulness(judge, VERSION, _row(answer="**Answer:**"), {})["reason"] == (
        "no claims"
    )
    assert judge.messages is None


def test_bad_reply_is_a_failure():
    result = judge_faithfulness(FakeJudge("{}"), VERSION, _row(), {"S1": "t"})
    assert result["status"] == "failed" and result["faithfulness"] is None


def test_prompt_version_registered():
    assert VERSION in FAITHFULNESS_PROMPTS
