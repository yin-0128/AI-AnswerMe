"""Display rules for the app's "Evidence and retrieval details" panel (application/presenter.py)."""

from __future__ import annotations

from ai_answerme.application.presenter import retrieval_details
from ai_answerme.domain.answer import EvidenceItem, GeneratedAnswer
from ai_answerme.observability.tracing import answer_trace


def _item(label: str, rank: int, score: float, page: int) -> EvidenceItem:
    return EvidenceItem(
        label=label,
        chunk_id=f"c{rank}",
        subject_id="operating_systems",
        source_id="os_notes_02",
        pages=[page],
        location=f"os_notes_02 slide {page}",
        text="slide text",
        retrieval_rank=rank,
        retrieval_score=score,
    )


def _answer(**fields) -> GeneratedAnswer:
    base = dict(
        question="Q?",
        subject_id="operating_systems",
        text="Answer [S2].",
        insufficient_evidence=False,
        cited_labels=["S2"],
        invalid_labels=[],
        evidence=[_item("S1", 1, 0.712, 9), _item("S2", 2, 0.6449, 12)],
        model={"name": "qwen3:8b"},
        prompt_version="answer-0.1",
        config_version="gen-0.15-think-long",
        timing={
            "retrieval_ms": 481.6,
            "check_seconds": 1.42,
            "ttft_seconds": 30.2,
            "total_seconds": 68.29,
            "prompt_tokens": 1429,
            "output_tokens": 2760,
            "tokens_per_second": 44.8,
            "done_reason": "stop",
        },
        route="worked",
        route_rule="calculate",
        abstention_check={"covered": True, "topic": "page replacement", "seconds": 1.42},
    )
    base.update(fields)
    return GeneratedAnswer(**base)


def _details(answer, trace_id=None, retrieval="retrieval-0.4"):
    trace = answer_trace(answer, trace_id="t1", retrieval_config_version=retrieval)
    return retrieval_details(answer, trace, trace_id=trace_id)


def test_rows_list_every_retrieved_slide_in_rank_order_with_score_and_citation():
    d = _details(_answer())
    assert d.rows == [
        {"Label": "S1", "Slide": "os_notes_02 slide 9", "Rank": 1, "Score": "0.712", "Cited": ""},
        {
            "Label": "S2",
            "Slide": "os_notes_02 slide 12",
            "Rank": 2,
            "Score": "0.645",
            "Cited": "yes",
        },
    ]


def test_facts_show_route_versions_check_timing_and_tokens():
    facts = _details(_answer()).facts
    assert "Route: worked (rule: calculate)" in facts
    assert (
        "Versions: config gen-0.15-think-long · prompt answer-0.1 · "
        "retrieval retrieval-0.4 · model qwen3:8b"
    ) in facts
    assert "Abstention check: topic found (page replacement)" in facts
    assert "Timing: retrieval 482 ms · check 1.4 s · first token 30.2 s · total 68.3 s" in facts
    assert "Tokens: prompt 1429 · output 2760 · 44.8 per second" in facts


def test_default_route_refusal_and_missing_values():
    answer = _answer(
        route=None,
        route_rule=None,
        insufficient_evidence=True,
        cited_labels=[],
        abstention_check={"covered": False, "topic": None, "seconds": 1.0},
        timing={"retrieval_ms": 500.0, "check_seconds": 1.0},
    )
    facts = _details(answer, retrieval=None).facts
    assert not any(f.startswith("Route:") for f in facts)
    assert "Abstention check: no excerpt covers the topic, so the model was not asked" in facts
    assert "Timing: retrieval 500 ms · check 1.0 s" in facts
    assert not any(f.startswith("Tokens:") for f in facts)
    assert any("retrieval unknown" in f for f in facts)


def test_cut_off_and_trace_id_are_reported():
    answer = _answer(timing={"total_seconds": 300.0, "done_reason": "length"})
    facts = _details(answer, trace_id="abc123").facts
    assert "The answer was cut off at the output limit." in facts
    assert "Trace ID: abc123" in facts
    assert not any(f.startswith("Trace ID") for f in _details(_answer()).facts)
