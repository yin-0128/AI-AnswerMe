import json
import logging
from datetime import UTC, datetime

from ai_answerme.domain.answer import EvidenceItem, GeneratedAnswer
from ai_answerme.observability.tracing import (
    TRACE_SCHEMA,
    TraceWriter,
    answer_trace,
    error_trace,
)

NOW = datetime(2026, 12, 13, 21, 30, 0, tzinfo=UTC)


def _evidence(label: str, rank: int, score: float, pages=(3,)) -> EvidenceItem:
    return EvidenceItem(
        label=label,
        chunk_id=f"os_notes_02#p{pages[0]}",
        subject_id="operating_systems",
        source_id="os_notes_02",
        pages=list(pages),
        location=f"os_notes_02 slide {pages[0]}",
        heading_path=["Processes"],
        text="secret slide text",
        retrieval_rank=rank,
        retrieval_score=score,
    )


def _answer(**fields) -> GeneratedAnswer:
    base = dict(
        question="What is a PCB?",
        subject_id="operating_systems",
        text="A PCB holds process state [S1].",
        search_query="What is a PCB?",
        insufficient_evidence=False,
        cited_labels=["S1"],
        invalid_labels=[],
        evidence=[_evidence("S1", 1, 0.71, (3,)), _evidence("S2", 2, 0.64, (4, 5))],
        model={"name": "qwen3:8b"},
        prompt_version="answer-0.1",
        config_version="gen-0.6",
        timing={
            "retrieval_ms": 480.2,
            "check_seconds": 1.4,
            "total_seconds": 5.1,
            "ttft_seconds": 2.0,
            "prompt_tokens": 1400,
            "output_tokens": 120,
            "tokens_per_second": 44.8,
            "done_reason": "stop",
        },
        route="fast",
        route_rule=None,
        abstention_check={"covered": True, "topic": "PCB", "quote": "A PCB...", "seconds": 1.4},
    )
    base.update(fields)
    return GeneratedAnswer(**base)


def test_answer_trace_records_retrieval_route_versions_and_timing():
    t = answer_trace(_answer(), trace_id="abc", retrieval_config_version="retrieval-0.4", now=NOW)
    assert t["schema"] == TRACE_SCHEMA
    assert t["trace_id"] == "abc"
    assert t["timestamp"] == "2026-12-13T21:30:00+00:00"
    assert t["outcome"] == "answered"
    assert t["route"] == "fast" and t["route_rule"] is None
    assert t["versions"] == {
        "config": "gen-0.6",
        "prompt": "answer-0.1",
        "retrieval": "retrieval-0.4",
        "model": "qwen3:8b",
    }
    assert t["retrieved"] == [
        {
            "label": "S1",
            "chunk_id": "os_notes_02#p3",
            "source_id": "os_notes_02",
            "pages": [3],
            "rank": 1,
            "score": 0.71,
            "cited": True,
        },
        {
            "label": "S2",
            "chunk_id": "os_notes_02#p4",
            "source_id": "os_notes_02",
            "pages": [4, 5],
            "rank": 2,
            "score": 0.64,
            "cited": False,
        },
    ]
    assert t["timing"]["retrieval_ms"] == 480.2
    assert t["tokens"] == {"prompt": 1400, "output": 120, "per_second": 44.8}
    assert t["answer"]["cited_labels"] == ["S1"]
    assert t["answer"]["truncated"] is False
    assert t["abstention_check"]["covered"] is True


def test_trace_never_contains_evidence_text():
    t = answer_trace(_answer(), trace_id="abc", now=NOW)
    assert "secret slide text" not in json.dumps(t)


def test_include_text_false_drops_question_answer_and_check_quote():
    t = answer_trace(_answer(), trace_id="abc", include_text=False, now=NOW)
    dumped = json.dumps(t)
    assert "PCB" not in dumped  # question, answer, check topic and quote all omitted
    assert t["question"] is None and t["answer"]["text"] is None
    assert len(t["question_sha256"]) == 64  # still lets repeated questions be grouped
    assert t["abstention_check"] == {"covered": True, "seconds": 1.4}


def test_include_text_true_keeps_question_and_answer():
    t = answer_trace(_answer(), trace_id="abc", now=NOW)
    assert t["question"] == "What is a PCB?"
    assert t["answer"]["text"] == "A PCB holds process state [S1]."


def test_outcome_and_truncation_flags():
    refused = answer_trace(_answer(insufficient_evidence=True, cited_labels=[]), trace_id="a")
    assert refused["outcome"] == "insufficient_evidence"
    cut = answer_trace(
        _answer(timing={"total_seconds": 300.0, "done_reason": "length"}), trace_id="b"
    )
    assert cut["answer"]["truncated"] is True
    assert cut["tokens"] == {"prompt": None, "output": None, "per_second": None}


def test_error_trace_keeps_category_not_traceback():
    try:
        raise ConnectionError("Ollama request to http://127.0.0.1:11434 failed")
    except ConnectionError as exc:
        t = error_trace("Q?", "tcpip_internetworking", exc, trace_id="e1", now=NOW)
    assert t["outcome"] == "error"
    assert t["error"]["type"] == "ConnectionError"
    assert "Ollama request" in t["error"]["message"]
    assert "Traceback" not in json.dumps(t)
    assert t["question"] == "Q?"
    long = error_trace("Q?", None, ValueError("x" * 5000), trace_id="e2", now=NOW)
    assert len(long["error"]["message"]) <= 500


def test_writer_appends_one_line_per_trace_in_a_daily_file(tmp_path):
    writer = TraceWriter(tmp_path / "traces")
    t1 = answer_trace(_answer(), trace_id="one", now=NOW)
    t2 = answer_trace(_answer(), trace_id="two", now=NOW)
    assert writer.write(t1) and writer.write(t2)
    path = tmp_path / "traces" / "2026-12-13.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["trace_id"] for line in lines] == ["one", "two"]


def test_writer_failure_is_logged_not_raised(tmp_path, caplog):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("file in the way", encoding="utf-8")
    writer = TraceWriter(blocker)
    with caplog.at_level(logging.WARNING):
        ok = writer.write(answer_trace(_answer(), trace_id="x", now=NOW))
    assert ok is False
    assert "trace" in caplog.text.lower()
