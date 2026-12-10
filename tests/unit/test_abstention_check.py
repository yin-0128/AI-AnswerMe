"""Pre-answer abstention check (generation/abstention_check.py, accuracy-strategy.md S5)."""

import pytest

from ai_answerme.application.answering import QuestionAnswerer
from ai_answerme.domain.answer import EvidenceItem
from ai_answerme.generation.abstention_check import (
    AbstentionChecker,
    check_messages,
    parse_check,
    verify_check,
)
from ai_answerme.generation.citations import is_insufficient
from ai_answerme.generation.llm import GenerationResult


def _ev(label: str, text: str) -> EvidenceItem:
    return EvidenceItem(
        label=label,
        chunk_id=f"c-{label}",
        subject_id="operating_systems",
        source_id="operating_systems:os_notes_10",
        pages=[14],
        location="os_notes_10 slide 14",
        text=text,
        retrieval_rank=1,
        retrieval_score=0.5,
    )


FIFO = _ev(
    "S1",
    "FIFO replacement. Treats page frames allocated to a process as a circular buffer. "
    "Pages are removed in round-robin style.",
)
LRU = _ev(
    "S2", "Least recently used (LRU): replaces the page that has not been referenced longest."
)


class _Fake:
    def __init__(self, text: str):
        self.text, self.calls = text, 0

    def generate(self, messages):
        self.calls += 1
        return GenerationResult(text=self.text, stats={"total_seconds": 0.1})

    def model_info(self):
        return {"name": "fake"}


def test_parse_reads_topic_and_quote():
    topic, quote = parse_check("TOPIC: Belady's anomaly\nQUOTE: NONE")
    assert topic == "Belady's anomaly"
    assert quote is None
    topic, quote = parse_check('**TOPIC:** FIFO replacement\n**QUOTE [S1]:** "Pages are removed."')
    assert topic == "FIFO replacement"
    assert quote == "Pages are removed."


def test_parse_of_unreadable_output_gives_nothing():
    assert parse_check("I think the excerpts cover it.") == (None, None)


def test_quote_found_in_an_excerpt_is_covered_and_located():
    verdict = verify_check(
        "FIFO page replacement",
        "Treats page frames allocated to a process as a  circular buffer.",
        [FIFO, LRU],
    )
    assert verdict.covered is True
    assert verdict.quote_found is True
    assert verdict.quote_label == "S1"


def test_quote_matching_ignores_quote_marks_and_case():
    verdict = verify_check("LRU", "\u201cleast recently used (lru): replaces the page\u201d", [LRU])
    assert verdict.quote_found is True


def test_none_quote_is_not_covered():
    verdict = verify_check("Belady's anomaly", None, [FIFO])
    assert verdict.covered is False
    assert "no excerpt" in verdict.reason


def test_code_checks_are_diagnostics_only():
    # Measured 2026-12-10: refusing on these code checks caused 21 of 27 wrong refusals on the
    # development split and caught no probe, so only the model's NONE refuses.
    invented = verify_check(
        "Belady's anomaly",
        "Belady's anomaly means more frames can cause more page faults under FIFO.",
        [FIFO, LRU],
    )
    assert (invented.covered, invented.quote_found) == (True, False)
    off_topic = verify_check("Belady's anomaly", "Pages are removed in round-robin style.", [FIFO])
    assert off_topic.covered is True
    assert off_topic.missing_topic_words == ["anomaly", "belady"]


def test_topic_words_match_plurals_and_possessives():
    ev = _ev("S1", "The five-state process model adds New and Exit states to the two-state model.")
    verdict = verify_check(
        "five-state process models", "The five-state process model adds New", [ev]
    )
    assert verdict.missing_topic_words == []


def test_check_prompt_versions_are_kept():
    for version in ("check-0.1", "check-0.2"):
        assert "QUOTE: NONE" in check_messages(version, "Q?", [FIFO])[0]["content"]


def test_unreadable_check_output_does_not_refuse():
    checker = AbstentionChecker(_Fake("Sure, here is my view."), "check-0.1")
    verdict = checker.check("Explain FIFO.", [FIFO])
    assert verdict.covered is True
    assert verdict.reason.startswith("unparsed")


def test_check_prompt_contains_question_and_excerpts():
    messages = check_messages("check-0.1", "Explain Belady's anomaly.", [FIFO])
    assert "Belady's anomaly" in messages[-1]["content"]
    assert "[S1]" in messages[-1]["content"]


class _Retriever:
    def search(self, query, k, subject_id=None):
        return []


def _answerer(check_text: str, answer_text: str = "FIFO removes pages in order [S1]."):
    answer_model = _Fake(answer_text)
    answerer = QuestionAnswerer(
        _Retriever(),
        answer_model,
        {
            "context": {"max_chunks": 8, "max_words": 1500},
            "prompt_version": "answer-0.1",
            "config_version": "test",
            "llm": {"model": "fake"},
        },
        {},
        checker=AbstentionChecker(_Fake(check_text), "check-0.1"),
    )
    answerer._evidence = lambda *a, **k: [FIFO, LRU]  # skip retrieval for the unit test
    return answerer, answer_model


def test_failed_check_refuses_without_calling_the_answer_model():
    answerer, answer_model = _answerer("TOPIC: Belady's anomaly\nQUOTE: NONE")
    answer = answerer.answer("Explain Belady's anomaly.", "operating_systems")
    assert answer.insufficient_evidence is True
    assert answer_model.calls == 0
    assert answer.abstention_check["covered"] is False
    assert answer.text.startswith("INSUFFICIENT EVIDENCE")
    assert "Belady's anomaly" in answer.text
    assert answer.cited_labels == []


def test_passed_check_answers_and_records_the_check():
    answerer, answer_model = _answerer(
        "TOPIC: FIFO replacement\nQUOTE: Pages are removed in round-robin style."
    )
    answer = answerer.answer("Explain FIFO replacement.", "operating_systems")
    assert answer_model.calls == 1
    assert answer.insufficient_evidence is False
    assert answer.abstention_check["covered"] is True
    assert "check_seconds" in answer.timing


def test_marker_on_a_later_line_counts_as_abstaining():
    text = "The excerpts do not cover the Spanning Tree Protocol.\nINSUFFICIENT EVIDENCE\nMissing."
    assert is_insufficient(text) is True
    assert is_insufficient("Part (a) is answered [S1].\nPart (b) is not covered.") is False


@pytest.mark.parametrize(
    "text",
    [
        # Unmarked refusals seen on development and validation runs (2026-12-10).
        "The question cannot be answered based on the provided excerpts. "
        "The excerpts do not mention hash tables, collisions, or chaining.",
        "The provided excerpts do not contain information about the BGP best-path selection "
        "process.\nMissing information: Details on BGP best-path selection criteria.",
        "The state transitions are not explicitly listed in the provided excerpts. The excerpts "
        "describe a 5-state model only. Therefore, the information is insufficient to answer "
        "the question about the 7-state model.",
        "The lecture notes do not cover the Windows scheduler.",
    ],
)
def test_unmarked_refusal_without_citations_counts_as_abstaining(text):
    assert is_insufficient(text) is True


@pytest.mark.parametrize(
    "text",
    [
        # Cited content: a partial answer that names a gap is still an answer.
        "The excerpts do not mention HTTP/2, but TCP is full duplex [S4].",
        "Part (a): a PCB holds process state [S1].\nThe excerpts do not cover part (b).",
        # Uncited answer that notes a gap, then answers anyway (validation run, 2026-12-09).
        "The default routes are not explicitly stated in the provided excerpts. However, "
        "R1 needs a default route to the Internet: ip route 0.0.0.0 0.0.0.0 S0/0.",
        # Uncited answer with no refusal wording.
        "New -> Ready -> Running -> Exit\nEvidence coverage: complete",
        # Refusal wording only after the first paragraph: the answer came first.
        "Use the PERT formula ET = (o + 4m + p) / 6.\n\n"
        "The excerpts do not contain the network diagram.",
    ],
)
def test_answers_with_gap_notes_are_not_abstentions(text):
    assert is_insufficient(text) is False


def test_routing_level_check_applies_to_every_route(tmp_path):
    import json
    import shutil
    from pathlib import Path

    from ai_answerme.application.answering import build_routed_answerer

    root = Path(__file__).resolve().parents[2]
    (tmp_path / "configs").mkdir()
    shutil.copy(root / "configs/experiments/retrieval-0.1-bm25.json", tmp_path / "configs/r.json")
    route = {
        "config_version": "gen-t",
        "retrieval_config": "configs/r.json",
        "context": {"max_chunks": 3, "max_words": 100},
        "prompt_version": "answer-0.1",
        "llm": {"model": "fake", "runtime": "ollama"},
    }
    for name in ("fast", "worked"):
        (tmp_path / f"{name}.json").write_text(json.dumps(route), encoding="utf-8")
    config = {
        "config_version": "route-t",
        "routing": {"default": "fast", "routes": {"fast": "fast.json", "worked": "worked.json"},
                    "rules": []},
        "abstention_check": {"prompt_version": "check-0.1"},
    }  # fmt: skip
    fakes = {n: _Fake("TOPIC: x\nQUOTE: NONE") for n in ("fast", "worked")}
    routed, info = build_routed_answerer(
        config,
        tmp_path,
        [],
        generators={n: _Fake("answer") for n in ("fast", "worked")},
        checker_generators=fakes,
    )
    assert {n: a.checker.prompt_version for n, a in routed.answerers.items()} == {
        "fast": "check-0.1",
        "worked": "check-0.1",
    }
