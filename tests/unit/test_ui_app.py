"""Smoke test of the Streamlit page with a fake answerer (no Ollama, no corpus).

Skipped when the optional ``ui`` extra (streamlit) is not installed.
"""

from __future__ import annotations

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


def _page(mode: str, trace_dir: str | None = None, chat_dir: str | None = None) -> None:
    from pathlib import Path

    from ai_answerme.domain.answer import EvidenceItem, GeneratedAnswer
    from ai_answerme.generation.llm import GenerationError
    from ai_answerme.observability.tracing import TraceWriter
    from ai_answerme.storage.chats import ChatStore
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
    store = ChatStore(Path(chat_dir)) if chat_dir else None
    subjects = {"operating_systems": "Operating Systems"}
    render(fake, subjects, "test-config", writer, "retrieval-t", store)


def _open(mode: str = "ok", trace_dir=None, chat_dir=None) -> AppTest:
    args = (mode, trace_dir and str(trace_dir), chat_dir and str(chat_dir))
    return AppTest.from_function(_page, args=args, default_timeout=30).run()


def _send(at: AppTest, question: str, **boxes: str) -> AppTest:
    for key, text in boxes.items():
        at.text_area(key=key).input(text)
    at.chat_input[0].set_value(question).run()
    assert not at.exception
    return at


def _ask(mode: str, question: str, trace_dir=None, chat_dir=None, **boxes: str) -> AppTest:
    return _send(_open(mode, trace_dir, chat_dir), question, **boxes)


def _click(at: AppTest, label: str) -> None:
    """Press the one button with this label and rerun the page."""
    (button,) = [b for b in at.button if b.label == label]
    button.click()
    at.run()
    assert not at.exception


def _answers(at: AppTest) -> list[str]:
    return [m.value for m in at.markdown if "Answer to:" in m.value]


def test_renders_answer_and_cited_source():
    at = _ask("ok", "What is a PCB?")
    assert any("Answer to: What is a PCB?" in m.value for m in at.markdown)
    answers = [m.value for m in at.markdown if "Answer to:" in m.value]
    assert answers == ["Answer to: What is a PCB? :blue-badge[S1]"]  # the live view was replaced
    assert not any("secret reasoning" in m.value for m in at.markdown)
    assert not at.status  # the progress box is gone
    assert not [b for b in at.button if b.label == "Stop"]
    assert [e.label for e in at.expander] == ["Slides to check (1)", "How this was answered"]
    assert ":blue-badge[S1] **Operating Systems notes 02, slide 9**" in [
        m.value for m in at.markdown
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


def test_blank_question_is_ignored():
    at = _ask("ok", "   ")
    assert not at.chat_message and not at.error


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
        "Figure (as described): Two tills.\nFind X in Figure 1. :blue-badge[S1]"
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


def _questions(at: AppTest) -> list[str]:
    return [m.text[0].value for m in at.chat_message if m.name == "user"]


def _menu(at: AppTest, chat_id: str, choice: str) -> None:
    next(m for m in at.menu_button if m.key == f"menu-{chat_id}").click(choice).run()
    assert not at.exception


def _saved(chat_dir):
    from ai_answerme.storage.chats import ChatStore

    return ChatStore(chat_dir).list()


def test_details_are_emptied_after_sending():
    at = _ask("ok", "What is a PCB?", background="A shop.")
    assert at.text_area(key="background").value == ""


def test_a_chat_holds_several_questions_answered_on_their_own():
    at = _ask("ok", "What is a PCB?")
    _send(at, "What is a thread?")
    assert _questions(at) == ["What is a PCB?", "What is a thread?"]
    assert _answers(at) == [
        "Answer to: What is a PCB? :blue-badge[S1]",
        "Answer to: What is a thread? :blue-badge[S1]",
    ]


def test_chats_are_kept_and_reopened_after_a_restart(tmp_path):
    _ask("ok", "What is a PCB?", chat_dir=tmp_path)
    at = _open("ok", chat_dir=tmp_path)
    assert not at.chat_message
    _click(at, "What is a PCB?")
    assert _answers(at) == ["Answer to: What is a PCB? :blue-badge[S1]"]
    _click(at, "New chat")
    _send(at, "What is a thread?")
    assert [c.title for c in _saved(tmp_path)] == ["What is a thread?", "What is a PCB?"]


def test_rename_chat(tmp_path):
    at = _ask("ok", "What is a PCB?", chat_dir=tmp_path)
    (chat,) = _saved(tmp_path)
    _menu(at, chat.id, "Rename")
    at.text_input(key=f"title-{chat.id}").input("Week 3")
    _click(at, "Rename")
    assert [c.title for c in _saved(tmp_path)] == ["Week 3"]


def test_delete_chat_asks_first(tmp_path):
    at = _ask("ok", "What is a PCB?", chat_dir=tmp_path)
    (chat,) = _saved(tmp_path)
    _menu(at, chat.id, "Delete")
    assert len(_saved(tmp_path)) == 1
    at.button(key="delete-ok").click().run()
    assert not at.exception
    assert _saved(tmp_path) == [] and not at.chat_message


def test_editing_replaces_only_that_question(tmp_path):
    at = _ask("ok", "What is a PCB?", chat_dir=tmp_path)
    _send(at, "What is a thread?")
    [b for b in at.button if b.label == "Edit"][0].click().run()
    turn = at.session_state["editing"]
    assert at.text_area(key=f"edit-question-{turn}").value == "What is a PCB?"
    at.text_area(key=f"edit-question-{turn}").input("What is a TCB?")
    at.text_area(key=f"edit-background-{turn}").input("A shop.")
    _click(at, "Ask again")
    assert _questions(at) == ["What is a TCB?", "What is a thread?"]
    assert "A shop.\nWhat is a TCB?" in _answers(at)[0]
    assert "What is a thread?" in _answers(at)[1]


def test_deleting_one_question_then_the_last(tmp_path):
    at = _ask("ok", "What is a PCB?", chat_dir=tmp_path)
    _send(at, "What is a thread?")
    for left in (["What is a thread?"], []):
        [b for b in at.button if b.label == "Delete"][0].click().run()
        at.button(key="delete-ok").click().run()
        assert not at.exception
        assert _questions(at) == left
    assert _saved(tmp_path) == []  # no empty chat is left behind


def test_failed_question_is_kept_and_can_be_tried_again(tmp_path):
    _ask("down", "What is a PCB?", chat_dir=tmp_path)
    at = _open("ok", chat_dir=tmp_path)
    _click(at, "What is a PCB?")
    assert len(at.error) == 1
    _click(at, "Try again")
    assert not at.error and "What is a PCB?" in _answers(at)[0]


def test_question_is_saved_before_it_is_answered(tmp_path):
    """A stopped answer leaves the question in the chat."""
    at = _ask("ok", "What is a PCB?", chat_dir=tmp_path)
    at.session_state["chat"].turns[0].update(view=None, details=None, trace_id=None)
    at.run()
    assert any("Stopped" in c.value for c in at.caption)
    assert [b for b in at.button if b.label == "Try again"]


def test_example_is_asked_with_its_subject():
    at = _open()
    # only subjects this installation has
    assert not [b for b in at.button if "ARP" in b.label]
    _click(at, "What four conditions are needed for deadlock?")
    assert _answers(at) == [
        "Answer to: What four conditions are needed for deadlock? :blue-badge[S1]"
    ]
    assert at.session_state["subject"] == "operating_systems"


def test_rating_and_note_are_saved_with_the_trace_id(tmp_path):
    import json

    at = _ask("ok", "What is a PCB?", str(tmp_path))
    trace_id = at.session_state["chat"].turns[0]["trace_id"]
    at.feedback[0].set_value(0).run()
    at.text_input(key=f"note-{trace_id}").input("Wrong slide").run()
    assert not at.exception
    lines = (tmp_path / "feedback.jsonl").read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    assert [(r["trace_id"], r["rating"], r["note"]) for r in records] == [
        (trace_id, "down", ""),
        (trace_id, "down", "Wrong slide"),
    ]


def test_close_app_says_goodbye_and_ends_the_program(monkeypatch):
    from ai_answerme.ui import streamlit_app

    exits = []
    monkeypatch.setattr(streamlit_app, "_exit_soon", lambda: exits.append(1))
    at = _open()
    assert not exits
    _click(at, "Close app")
    assert exits == [1]
    assert "closed" in at.success[0].value and not at.chat_input


def test_no_rating_is_offered_without_traces():
    assert not _ask("ok", "What is a PCB?").feedback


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
    assert not at.chat_input  # no message box without a working answerer


def test_trace_writer_arguments():
    from ai_answerme.ui.streamlit_app import DEFAULT_TRACE_DIR, PROJECT_ROOT, trace_writer

    assert trace_writer([]).directory == DEFAULT_TRACE_DIR
    assert trace_writer(["--no-trace"]) is None
    assert trace_writer(["--trace-dir", "tmp/t"]).directory == PROJECT_ROOT / "tmp/t"
    assert trace_writer(["--config", "x.json"]).directory == DEFAULT_TRACE_DIR


def test_chat_store_arguments():
    from ai_answerme.ui.streamlit_app import DEFAULT_CHAT_DIR, PROJECT_ROOT, chat_store

    assert chat_store([]).directory == DEFAULT_CHAT_DIR
    assert chat_store(["--no-chats"]) is None
    assert chat_store(["--chat-dir", "tmp/c"]).directory == PROJECT_ROOT / "tmp/c"
