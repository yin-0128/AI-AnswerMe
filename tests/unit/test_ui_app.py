"""Smoke test of the Streamlit page with a fake answerer (no Ollama, no corpus).

Skipped when the optional ``ui`` extra (streamlit) is not installed.
"""

from __future__ import annotations

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


def _page(mode: str) -> None:
    from ai_answerme.domain.answer import EvidenceItem, GeneratedAnswer
    from ai_answerme.generation.llm import GenerationError
    from ai_answerme.ui.streamlit_app import render

    def fake(question, subject_id, marks):
        if mode == "down":
            raise GenerationError("Ollama request to http://127.0.0.1:11434 failed")
        item = EvidenceItem(
            label="S1",
            chunk_id="c1",
            subject_id="operating_systems",
            source_id="os_notes_02",
            pages=[9],
            location="os_notes_02 slide 9",
            text="The PCB holds the process state.",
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

    render(fake, {"operating_systems": "Operating Systems"}, "test-config")


def _ask(mode: str, question: str) -> AppTest:
    at = AppTest.from_function(_page, args=(mode,), default_timeout=30)
    at.run()
    at.text_area[0].input(question)
    at.button[0].click()
    at.run()
    assert not at.exception
    return at


def test_renders_answer_and_cited_source():
    at = _ask("ok", "What is a PCB?")
    assert any("Answer to: What is a PCB?" in m.value for m in at.markdown)
    assert [e.label for e in at.expander] == ["[S1] os_notes_02 slide 9"]
    assert not at.error


def test_ollama_down_shows_plain_error():
    at = _ask("down", "What is a PCB?")
    assert len(at.error) == 1
    assert "Ollama" in at.error[0].value
    assert "127.0.0.1" not in at.error[0].value


def test_empty_question_is_rejected():
    at = _ask("ok", "   ")
    assert at.error[0].value == "Please type a question."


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
