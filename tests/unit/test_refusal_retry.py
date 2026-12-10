"""Retry once when the answer model refuses although the pre-answer check found the topic
(generation-design.md §3i, fix 1 after the held-out test run)."""

import pytest

from ai_answerme.application.answering import QuestionAnswerer
from ai_answerme.domain.answer import EvidenceItem
from ai_answerme.generation.abstention_check import (
    RETRY_NOTES,
    AbstentionChecker,
    retry_messages,
)
from ai_answerme.generation.llm import GenerationResult

BANKER = EvidenceItem(
    label="S1",
    chunk_id="c-S1",
    subject_id="operating_systems",
    source_id="operating_systems:os_notes_08",
    pages=[20],
    location="os_notes_08 slide 20",
    text="Banker's algorithm: a state is safe if there is a sequence in which every process "
    "can finish with the available resources.",
    retrieval_rank=1,
    retrieval_score=0.5,
)
QUESTION = (
    "Using the data in Table 4.1, apply the Banker's algorithm to decide if P1's request is safe."
)
REFUSAL = "INSUFFICIENT EVIDENCE\nTable 4.1 is not present in the lecture-note excerpts."
ANSWER = "Need = Max - Allocation; the sequence P1, P3, P0, P2, P4 finishes, so it is safe [S1]."


class _Seq:
    """Fake generator: returns the given replies in order and records the messages."""

    def __init__(self, *replies: str):
        self.replies, self.messages = list(replies), []

    def generate(self, messages):
        self.messages.append(messages)
        return GenerationResult(text=self.replies.pop(0), stats={"total_seconds": 1.0})

    def model_info(self):
        return {"name": "fake"}


def _answerer(check_reply: str, *answers: str, retry: str | None = "retry-0.1"):
    check = {"prompt_version": "check-0.2", **({"retry_refusal": retry} if retry else {})}
    model = _Seq(*answers)
    answerer = QuestionAnswerer(
        object(),
        model,
        {
            "context": {"max_chunks": 8, "max_words": 1500},
            "prompt_version": "answer-0.1",
            "config_version": "test",
            "llm": {"model": "fake"},
            "abstention_check": check,
        },
        {},
        checker=AbstentionChecker(_Seq(check_reply), "check-0.2"),
    )
    answerer._evidence = lambda *a, **k: [BANKER]
    return answerer, model


COVERED = "TOPIC: Banker's algorithm\nQUOTE: a state is safe if there is a sequence"


def test_refusal_after_a_passed_check_is_retried_once_with_the_note():
    answerer, model = _answerer(COVERED, REFUSAL, ANSWER)
    answer = answerer.answer(QUESTION, "operating_systems")
    assert len(model.messages) == 2
    retry_user = model.messages[1][-1]["content"]
    assert QUESTION in retry_user
    assert "a state is safe if there is a sequence" in retry_user
    assert "given in the question" in retry_user
    assert model.messages[1][0] == model.messages[0][0]  # same system prompt
    assert answer.text == ANSWER
    assert answer.insufficient_evidence is False
    assert answer.cited_labels == ["S1"]
    assert answer.refusal_retry["first_answer"] == REFUSAL
    assert answer.refusal_retry["note_version"] == "retry-0.1"
    assert answer.timing["total_seconds"] == 2.0
    assert answer.timing["retry_seconds"] == 1.0


def test_a_second_refusal_stands():
    answerer, model = _answerer(COVERED, REFUSAL, REFUSAL)
    answer = answerer.answer(QUESTION, "operating_systems")
    assert len(model.messages) == 2
    assert answer.insufficient_evidence is True
    assert answer.refusal_retry["first_answer"] == REFUSAL


def test_no_retry_when_the_first_answer_answers():
    answerer, model = _answerer(COVERED, ANSWER)
    answer = answerer.answer(QUESTION, "operating_systems")
    assert len(model.messages) == 1
    assert answer.refusal_retry is None


def test_no_retry_without_the_setting():
    answerer, model = _answerer(COVERED, REFUSAL, retry=None)
    answer = answerer.answer(QUESTION, "operating_systems")
    assert len(model.messages) == 1
    assert answer.insufficient_evidence is True
    assert answer.refusal_retry is None


def test_no_retry_when_the_check_output_was_unreadable():
    # An unparsed check passes the question on, but names no topic to point the model to.
    answerer, model = _answerer("Sure, here is my view.", REFUSAL, ANSWER)
    answer = answerer.answer(QUESTION, "operating_systems")
    assert len(model.messages) == 1
    assert answer.insufficient_evidence is True


def test_retry_messages_keep_the_original_and_add_the_note():
    original = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "Q?"}]
    retried = retry_messages("retry-0.1", original, "Banker's algorithm", "safe sequence", "S1")
    assert original[-1]["content"] == "Q?"  # not mutated
    assert retried[0] == original[0]
    assert retried[-1]["content"].startswith("Q?")
    assert "[S1]" in retried[-1]["content"]
    with pytest.raises(ValueError):
        retry_messages("retry-9.9", original, "t", "q", "S1")


def test_retry_note_versions_are_kept():
    assert "retry-0.1" in RETRY_NOTES
