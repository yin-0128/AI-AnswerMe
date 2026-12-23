"""Smoke test of the Streamlit page with a fake answerer (no Ollama, no corpus).

Skipped when the optional ``ui`` extra (streamlit) is not installed.
"""

from __future__ import annotations

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


def _page(mode: str, trace_dir: str | None = None) -> None:
    from pathlib import Path

    from ai_answerme.domain.answer import EvidenceItem, GeneratedAnswer
    from ai_answerme.generation.llm import GenerationError
    from ai_answerme.observability.tracing import TraceWriter
    from ai_answerme.ui.streamlit_app import render

    def fake(question, subject_id, marks, retrieval_query=None, on_stream=None):
        if on_stream is not None:  # stream like the worked route: reasoning, then the answer
            on_stream("thinking", "secret reasoning")
            on_stream("answer", "Answer to: ")
        if mode == "down":
            raise GenerationError("Ollama request to http://127.0.0.1:11434 failed")
        if on_stream is not None:
            on_stream("answer", f"{question} [S1]")
        item = EvidenceItem(
            label="S1",
            chunk_id="c1",
            subject_id="operating_systems",
            source_id="os_notes_02",
            pages=[9],
            location="os_notes_02 slide 9",
            text=f"Searched for: {retrieval_query}",
            retrieval_rank=1,
            retrieval_score=0.9,
        )
        return GeneratedAnswer(
            question=question,
            subject_id=subject_id,
            text=f"Answer to: {question} [S1]",
            insufficient_evidence=False,
            cited_labels=["S1"],
            invalid_labels=[],
            evidence=[item],
            model={"name": "fake"},
            prompt_version="p",
            config_version="c",
            timing={"total_seconds": 1.0},
        )

    writer = TraceWriter(Path(trace_dir)) if trace_dir else None
    render(fake, {"operating_systems": "Operating Systems"}, "test-config", writer, "retrieval-t")


def _ask(mode: str, question: str, trace_dir: str | None = None, **boxes: str) -> AppTest:
    at = AppTest.from_function(_page, args=(mode, trace_dir), default_timeout=30)
    at.run()
    at.text_area(key="question").input(question)
    for key, text in boxes.items():
        at.text_area(key=key).input(text)
    at.button[0].click()
    at.run()
    assert not at.exception
    return at


def test_renders_answer_and_cited_source():
    at = _ask("ok", "What is a PCB?")
    assert any("Answer to: What is a PCB?" in m.value for m in at.markdown)
    answers = [m.value for m in at.markdown if "Answer to:" in m.value]
    assert answers == ["Answer to: What is a PCB? [S1]"]  # the live view was replaced
    assert not any("secret reasoning" in m.value for m in at.markdown)
    assert not at.info  # the "working through the problem" note is gone
    assert [e.label for e in at.expander] == [
        "Part of a longer question, or uses a figure or table?",
        "[S1] os_notes_02 slide 9",
        "Evidence and retrieval details",
    ]
    assert not at.error


def test_details_panel_lists_retrieval_and_versions():
    at = _ask("ok", "What is a PCB?")
    assert len(at.table) == 1
    captions = [c.value for c in at.caption]
    assert any("retrieval retrieval-t" in c for c in captions)
    assert not any(c.startswith("Trace ID") for c in captions)  # tracing off: no ID shown


def test_answer_is_traced_and_its_id_shown(tmp_path):
    import json

    at = _ask("ok", "What is a PCB?", str(tmp_path))
    files = list(tmp_path.glob("*.jsonl"))
    assert len(files) == 1
    trace = json.loads(files[0].read_text(encoding="utf-8"))
    assert trace["outcome"] == "answered" and trace["versions"]["retrieval"] == "retrieval-t"
    assert trace["retrieved"][0]["cited"] is True
    assert f"Trace ID: {trace['trace_id']}" in [c.value for c in at.caption]


def test_failure_is_traced_as_error(tmp_path):
    import json

    _ask("down", "What is a PCB?", str(tmp_path))
    (line,) = next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
    trace = json.loads(line)
    assert trace["outcome"] == "error" and trace["error"]["type"] == "GenerationError"


def test_ollama_down_shows_plain_error():
    at = _ask("down", "What is a PCB?")
    assert len(at.error) == 1
    assert "Ollama" in at.error[0].value
    assert "127.0.0.1" not in at.error[0].value
    assert not any("Answer to:" in m.value for m in at.markdown)  # partial answer cleared


def test_empty_question_is_rejected():
    at = _ask("ok", "   ")
    assert at.error[0].value == "Please type a question."


def test_extra_boxes_reach_the_model_but_earlier_parts_not_the_search():
    at = _ask(
        "ok",
        "Find X in Figure 1.",
        background="A shop.",
        earlier="(i) Name one.",
        figure="Two tills.",
    )
    (answer,) = [m.value for m in at.markdown if "Answer to:" in m.value]
    assert answer == (
        "Answer to: A shop.\nEarlier parts of this question:\n(i) Name one.\n"
        "Figure (as described): Two tills.\nFind X in Figure 1. [S1]"
    )
    assert not at.warning
    assert "Searched for: A shop.\nFigure (as described): Two tills.\nFind X in Figure 1." in [
        t.value for t in at.text
    ]


def test_question_naming_a_figure_without_details_is_flagged_but_answered():
    at = _ask("ok", "Based on Figure 1.1, find X.")
    assert len(at.warning) == 1 and "figure or table" in at.warning[0].value
    assert any("Answer to:" in m.value for m in at.markdown)


def test_boxes_share_one_length_limit():
    at = _ask("ok", "q" * 3000, background="b" * 3000)
    assert len(at.error) == 1 and "4,000" in at.error[0].value
    assert not any("Answer to:" in m.value for m in at.markdown)


def _startup_fails() -> None:
    from ai_answerme.retrieval.embeddings import EmbeddingError
    from ai_answerme.ui.streamlit_app import run_app

    def load():
        raise EmbeddingError("Ollama request to http://127.0.0.1:11434/api/tags failed")

    run_app(load, {"operating_systems": "Operating Systems"})


def test_startup_with_ollama_down_shows_plain_error():
    at = AppTest.from_function(_startup_fails, default_timeout=30)
    at.run()
    assert not at.exception
    assert len(at.error) == 1
    assert "Ollama" in at.error[0].value and "127.0.0.1" not in at.error[0].value
    assert not at.text_area  # no question form without a working answerer


def test_trace_writer_arguments():
    from ai_answerme.ui.streamlit_app import DEFAULT_TRACE_DIR, PROJECT_ROOT, trace_writer

    assert trace_writer([]).directory == DEFAULT_TRACE_DIR
    assert trace_writer(["--no-trace"]) is None
    assert trace_writer(["--trace-dir", "tmp/t"]).directory == PROJECT_ROOT / "tmp/t"
    assert trace_writer(["--config", "x.json"]).directory == DEFAULT_TRACE_DIR
