"""Rescue for cut-off answers (calculation-improvement-design.md, E1): when the answer model
stops on the output limit, one more call (thinking off) writes the answer from the end of
its working."""

from __future__ import annotations

import pytest

from ai_answerme.application.answering import QuestionAnswerer
from ai_answerme.domain.answer import EvidenceItem
from ai_answerme.generation.llm import GenerationResult
from ai_answerme.generation.rescue import RESCUE_NOTES, rescue_messages
from tests.unit.test_streaming import _chunks
from tests.unit.test_tool_loop import _fake_server

PAGING = EvidenceItem(
    label="S1",
    chunk_id="c-S1",
    subject_id="operating_systems",
    source_id="operating_systems:os_notes_07",
    pages=[12],
    location="os_notes_07 slide 12",
    text="Two-level paging: the root page table maps the pages of the user page table.",
    retrieval_rank=1,
    retrieval_score=0.5,
)
QUESTION = "Calculate the size of the root page table for 32 GB with 8 KB pages and 4-byte PTEs."
WORKING = "pages = 2^35 / 2^13 = 2^22. user table = 2^22 x 4 = 16 MB. 16 MB / 8 KB = 2048"
RESCUED = "The root page table has 2048 entries x 4 bytes = 8 KB [S1]."


class _Seq:
    """Fake generator: returns the given results in order and records the messages."""

    def __init__(self, *results: GenerationResult):
        self.results, self.messages = list(results), []

    def generate(self, messages):
        self.messages.append(messages)
        return self.results.pop(0)

    def model_info(self):
        return {"name": "fake"}


def _cut(text: str = "", thinking: str = WORKING) -> GenerationResult:
    return GenerationResult(
        text=text,
        stats={"total_seconds": 240.0, "done_reason": "length", "output_tokens": 11000},
        thinking=thinking,
    )


def _done(text: str, seconds: float = 20.0) -> GenerationResult:
    return GenerationResult(
        text=text, stats={"total_seconds": seconds, "done_reason": "stop", "output_tokens": 90}
    )


def _answerer(answer_model, rescuer=None, rescue: dict | None = None):
    config = {
        "context": {"max_chunks": 8, "max_words": 1500},
        "prompt_version": "answer-0.1",
        "config_version": "test",
        "llm": {"model": "fake"},
    }
    if rescue is not None:
        config["rescue_on_length"] = rescue
    answerer = QuestionAnswerer(object(), answer_model, config, {}, rescuer=rescuer)
    answerer._evidence = lambda *a, **k: [PAGING]
    return answerer


RESCUE = {"prompt_version": "rescue-0.1", "max_working_chars": 24000}


def test_a_cut_off_answer_is_finished_from_its_working():
    rescuer = _Seq(_done(RESCUED))
    answer = _answerer(_Seq(_cut()), rescuer, RESCUE).answer(QUESTION, "operating_systems")
    assert answer.text == RESCUED
    assert answer.cited_labels == ["S1"]
    sent = rescuer.messages[0]
    assert sent[0]["role"] == "system"
    assert QUESTION in sent[-1]["content"]
    assert WORKING in sent[-1]["content"]
    # The record keeps the cut-off facts; the timing adds both calls.
    assert answer.cutoff_rescue["prompt_version"] == "rescue-0.1"
    assert answer.cutoff_rescue["first_done_reason"] == "length"
    assert answer.cutoff_rescue["working_chars"] == len(WORKING)
    assert answer.timing["total_seconds"] == 260.0
    assert answer.timing["rescue_seconds"] == 20.0
    assert answer.timing["done_reason"] == "stop"


def test_no_rescue_when_the_answer_finished():
    rescuer = _Seq()
    answer = _answerer(_Seq(_done("Done [S1].")), rescuer, RESCUE).answer(QUESTION)
    assert rescuer.messages == []
    assert answer.cutoff_rescue is None
    assert answer.timing["done_reason"] == "stop"
    assert answer.text == "Done [S1]."


def test_no_rescue_without_the_setting():
    answer = _answerer(_Seq(_cut())).answer(QUESTION)
    assert answer.cutoff_rescue is None
    assert answer.timing["done_reason"] == "length"  # still scored as cut off (T)


def test_only_the_end_of_long_working_is_sent():
    long_working = "early step. " * 5000 + "LATEST VALUES 2048"
    rescuer = _Seq(_done(RESCUED))
    answer = _answerer(
        _Seq(_cut(thinking=long_working)), rescuer, {**RESCUE, "max_working_chars": 1000}
    ).answer(QUESTION)
    content = rescuer.messages[0][-1]["content"]
    assert "LATEST VALUES 2048" in content
    assert content.count("early step.") < 100
    assert answer.cutoff_rescue["working_chars"] == 1000
    assert answer.cutoff_rescue["working_trimmed"] is True


def test_a_partial_answer_text_is_passed_on_too():
    rescuer = _Seq(_done(RESCUED))
    _answerer(_Seq(_cut(text="Step 1: pages = 2^22")), rescuer, RESCUE).answer(QUESTION)
    assert "Step 1: pages = 2^22" in rescuer.messages[0][-1]["content"]


def test_rescue_messages_keep_the_original_and_reject_unknown_versions():
    original = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "Q?"}]
    out, kept, trimmed = rescue_messages("rescue-0.1", original, "work", "", 100)
    assert original[-1]["content"] == "Q?"  # not mutated
    assert out[0] == original[0]
    assert out[-1]["content"].startswith("Q?")
    assert (kept, trimmed) == (4, False)
    with pytest.raises(ValueError):
        rescue_messages("rescue-9.9", original, "w", "", 100)
    assert "rescue-0.1" in RESCUE_NOTES


def test_ollama_chat_keeps_the_thinking_text(monkeypatch):
    from ai_answerme.generation.llm import OllamaChat

    _fake_server(monkeypatch, [_chunks(("thinking", "a "), ("thinking", "b"), ("answer", "x"))])
    result = OllamaChat("m", think=True).generate([{"role": "user", "content": "q"}])
    assert result.thinking == "a b"
    assert result.text == "x"
