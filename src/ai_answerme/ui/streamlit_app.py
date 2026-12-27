"""AI-ANSWERME student app: a chat that answers from the lecture notes and cites the slides.

    streamlit run src/ai_answerme/ui/streamlit_app.py
    streamlit run src/ai_answerme/ui/streamlit_app.py -- --config configs/route-0.2.json

The generation config comes from ``--config``, else the ``AI_ANSWERME_GENERATION_CONFIG``
environment variable, else ``configs/generation.json``. Streamlit calls the application
layer directly (application/answering.py, the same path as scripts/ask.py); display rules
live in ui/presenter.py. Needs Ollama running and the processed corpus in data/processed/.

Each question (or failure) is traced to ``data/traces/<date>.jsonl`` (observability/
tracing.py); ``-- --no-trace`` turns that off. The "How this was answered" panel
under an answer shows the same record. A thumbs up or down goes to ``feedback.jsonl`` in the
same folder. Chats are saved in ``data/chats/`` (storage/chats.py); ``-- --no-chats`` keeps
them in the open page only.

Each question is answered on its own: the model does not see the other questions of a chat,
as in the evaluation.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

import streamlit as st

from ai_answerme.application.question_input import compose_question, missing_figure
from ai_answerme.domain.answer import GeneratedAnswer
from ai_answerme.observability.tracing import (
    TraceWriter,
    answer_trace,
    error_trace,
    new_trace_id,
)
from ai_answerme.storage.chats import Chat, ChatStore
from ai_answerme.ui.presenter import (
    AnswerView,
    RetrievalDetails,
    SourceView,
    badge_citations,
    describe_error,
    friendly_location,
    neutralise_links,
    present,
    retrieval_details,
    short_label,
    streaming_view,
    view_from_dict,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = PROJECT_ROOT / "configs/generation.json"
DEFAULT_TRACE_DIR = PROJECT_ROOT / "data/traces"
DEFAULT_CHAT_DIR = PROJECT_ROOT / "data/chats"
CONFIG_ENV = "AI_ANSWERME_GENERATION_CONFIG"
MAX_QUESTION_CHARS = 4000  # all question boxes together, so the prompt fits the model's context
STREAM_REFRESH_SECONDS = 0.15  # redraw the live answer at most this often
MAX_TITLE_CHARS = 80
ALL_SUBJECTS = "all"
DETAILS = ("background", "earlier", "figure")  # optional boxes beside the question
SHORT_NAMES = {
    "oosad": "OOSAD",
    "operating_systems": "Operating Systems",
    "tcpip_internetworking": "TCP/IP",
}
# General topics from the notes, not exam questions.
EXAMPLES = [
    ("operating_systems", "How does a process differ from a thread?"),
    ("tcpip_internetworking", "How does ARP find a MAC address?"),
    ("oosad", "When do use cases include or extend?"),
    ("operating_systems", "What four conditions are needed for deadlock?"),
    ("tcpip_internetworking", "Calculate four equal subnets of 192.168.10.0/24."),
    ("oosad", "What are the main ideas of object orientation?"),
]

log = logging.getLogger("ai_answerme.ui")

# (question, subject_id or None, marks or None, retrieval_query=text to search with,
# on_stream=callback or None) -> answer
AnswerFn = Callable[..., GeneratedAnswer]


class LiveAnswer:
    """Shows progress and the answer while it is generated (``on_stream`` of the answering
    layer).

    Reasoning text is never shown, only a note that the model is working the problem out.
    The partial answer goes through presenter.streaming_view (link guard); the final,
    checked answer replaces it (``clear``). Pressing Stop reruns the page, which ends this
    run at its next update and closes the request to the model."""

    def __init__(self) -> None:
        self.box = st.empty()
        with self.box.container():
            self.status = st.status("Searching your lecture notes…")
            with st.container(horizontal=True, vertical_alignment="center"):
                st.caption(
                    "Most answers take a few seconds. Calculations and diagrams can take "
                    "several minutes. Using other buttons stops the answer."
                )
                st.button("Stop", icon=":material/stop_circle:", key="stop")
        self.live = st.empty()
        self.text = ""
        self.started = time.monotonic()
        self.last_draw = 0.0
        self.last_label = ""

    def _label(self, text: str) -> None:
        if text != self.last_label:
            self.last_label = text
            self.status.update(label=text)

    def __call__(self, kind: str, piece: str) -> None:
        now = time.monotonic()
        if kind == "thinking":
            self._label(f"Working through the problem… {int(now - self.started)} s")
            return
        self._label("Writing the answer…")
        self.text += piece
        if now - self.last_draw >= STREAM_REFRESH_SECONDS:
            self.last_draw = now
            self.live.markdown(streaming_view(self.text))

    def clear(self) -> None:
        self.box.empty()
        self.live.empty()


def config_path(argv: list[str]) -> Path:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", type=Path)
    args, _ = parser.parse_known_args(argv)
    path = args.config or os.environ.get(CONFIG_ENV) or DEFAULT_CONFIG
    path = Path(path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def trace_writer(argv: list[str]) -> TraceWriter | None:
    """``--no-trace`` turns tracing off; ``--trace-dir`` moves it (default data/traces)."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--no-trace", action="store_true")
    parser.add_argument("--trace-dir", type=Path)
    args, _ = parser.parse_known_args(argv)
    if args.no_trace:
        return None
    path = args.trace_dir or DEFAULT_TRACE_DIR
    return TraceWriter(path if path.is_absolute() else PROJECT_ROOT / path)


def chat_store(argv: list[str]) -> ChatStore | None:
    """``--no-chats`` saves nothing; ``--chat-dir`` moves the files (default data/chats)."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--no-chats", action="store_true")
    parser.add_argument("--chat-dir", type=Path)
    args, _ = parser.parse_known_args(argv)
    if args.no_chats:
        return None
    path = args.chat_dir or DEFAULT_CHAT_DIR
    return ChatStore(path if path.is_absolute() else PROJECT_ROOT / path)


def load_subjects() -> dict[str, str]:
    """subject_id -> display title, from the approved subject list."""
    data = json.loads((PROJECT_ROOT / "configs/evaluation_dataset.json").read_text("utf-8"))
    return {sid: s["title"] for sid, s in data["subjects"].items()}


@st.cache_resource(show_spinner="Loading lecture notes and search index…")
def load_answerer(path: str):
    """Built once per config and shared across sessions (documents, index, model clients)."""
    from ai_answerme.application.answering import (
        build_answerer,
        build_routed_answerer,
        load_config,
    )
    from ai_answerme.evaluation.retrieval_eval import load_documents

    config = load_config(Path(path))
    docs = load_documents(PROJECT_ROOT / "data/processed")
    build = build_routed_answerer if "routing" in config else build_answerer
    answerer, info = build(config, PROJECT_ROOT, docs)
    retrieval_version = info.get("retrieval_config", {}).get("config_version")
    return answerer, config["config_version"], retrieval_version


# --- Changing chats (called from buttons, before the page is drawn again) ---


def _save(store: ChatStore | None, chat: Chat, touch: bool = True) -> None:
    if store is not None and not store.save(chat, touch=touch):
        st.toast("This chat could not be saved.", icon=":material/error:")


def _find(chat: Chat | None, turn_id: str) -> dict | None:
    return next((t for t in chat.turns if t["id"] == turn_id), None) if chat else None


def _new_chat() -> None:
    st.session_state["chat"] = None
    st.session_state["editing"] = None


def _open_chat(store: ChatStore, chat_id: str) -> None:
    st.session_state["chat"] = store.load(chat_id)
    st.session_state["editing"] = None
    if st.session_state["chat"] is None:
        st.toast("This chat could not be opened.", icon=":material/error:")


def _ask(store: ChatStore | None, boxes: dict[str, str], marks: float | None, subject: str) -> None:
    """Add a question to the open chat (or a new one) and queue it for answering.

    It is saved before it is answered, so a stopped or failed question is not lost."""
    state = st.session_state
    if not boxes["question"].strip():
        return
    if state["chat"] is None:
        title = short_label(neutralise_links(boxes["question"])[0], MAX_TITLE_CHARS)
        state["chat"] = Chat(title)
    turn = {"id": new_trace_id(), **_unanswered(boxes, marks, subject)}
    state["chat"].turns.append(turn)
    state["editing"] = None
    state["job"] = turn["id"]
    _save(store, state["chat"])


def _unanswered(boxes: dict[str, str], marks: float | None, subject: str) -> dict:
    return {
        "boxes": boxes,
        "marks": marks,
        "subject": subject,
        "trace_id": None,
        "notices": [],
        "view": None,
        "details": None,
        "error": None,
        "rating": None,
        "note": "",
    }


def _send(store: ChatStore | None) -> None:
    """The message box was submitted: take the details along and empty them."""
    state = st.session_state
    boxes = {"question": state["prompt"] or "", **{k: state.get(k) or "" for k in DETAILS}}
    _ask(store, boxes, state.get("marks"), state["subject"])
    for key in DETAILS:
        state[key] = ""
    state["marks"] = None


def _ask_example(store: ChatStore | None, subject: str, question: str) -> None:
    st.session_state["subject"] = subject
    _ask(store, {"question": question, **dict.fromkeys(DETAILS, "")}, None, subject)


def _retry(turn_id: str) -> None:
    st.session_state["job"] = turn_id


def _start_edit(turn_id: str | None) -> None:
    st.session_state["editing"] = turn_id


def _finish_edit(store: ChatStore | None, turn_id: str) -> None:
    """Replace the question and answer it again. Other questions in the chat are unaffected."""
    state = st.session_state
    turn = _find(state["chat"], turn_id)
    if turn is None:
        return
    boxes = {k: state[f"edit-{k}-{turn_id}"] or "" for k in ("question", *DETAILS)}
    if not boxes["question"].strip():
        st.toast("Please type a question.", icon=":material/error:")
        return
    marks, subject = state[f"edit-marks-{turn_id}"], state[f"edit-subject-{turn_id}"]
    turn.update(_unanswered(boxes, marks, subject))
    state["editing"] = None
    state["job"] = turn_id
    _save(store, state["chat"])


@st.dialog("Rename chat")
def _rename_dialog(store: ChatStore, chat_id: str, title: str) -> None:
    new = st.text_input("Name", value=title, max_chars=MAX_TITLE_CHARS, key=f"title-{chat_id}")
    if st.button("Rename", type="primary", key="rename-ok") and new.strip():
        current = st.session_state["chat"]
        chat = current if current and current.id == chat_id else store.load(chat_id)
        if chat is not None:
            chat.title = new.strip()
            _save(store, chat, touch=False)
        st.rerun()


@st.dialog("Delete?")
def _delete_dialog(
    store: ChatStore | None, chat_id: str, title: str, turn_id: str | None = None
) -> None:
    """Delete a whole chat, or one question of the open chat."""
    st.text(title)
    st.caption(
        "This cannot be undone. The private log in data/traces, used to improve the "
        "assistant, keeps its own copy."
    )
    if not st.button("Delete", type="primary", key="delete-ok"):
        return
    state = st.session_state
    chat = state["chat"]
    if turn_id is not None and chat is not None:
        chat.turns = [t for t in chat.turns if t["id"] != turn_id]
        if chat.turns:
            _save(store, chat, touch=False)
            st.rerun()
    if store is not None and not store.delete(chat_id):
        st.error("The chat could not be deleted.")
        return
    if chat is not None and chat.id == chat_id:
        _new_chat()
    st.rerun()


def _exit_soon() -> None:
    """End the whole program after the goodbye message has reached the browser.

    A direct exit, because Streamlit's own shutdown waits for open browser connections
    without a time limit and can hang. Nothing is lost: chats, traces and ratings are written
    and closed as they happen."""
    threading.Timer(1.0, os._exit, args=(0,)).start()


# --- Drawing the page ---


def _sidebar(store: ChatStore | None, version: str | None) -> None:
    chat = st.session_state["chat"]
    with st.sidebar:
        st.title("AI-ANSWERME")
        st.button(
            "New chat",
            key="new",
            icon=":material/edit_square:",
            on_click=_new_chat,
            width="stretch",
        )
        st.caption("Your chats" if store is not None else "Chats are not being saved.")
        for item in store.list() if store is not None else []:
            with st.container(horizontal=True, gap="small", vertical_alignment="center"):
                st.button(
                    short_label(item.title, 26),
                    key=f"open-{item.id}",
                    type="secondary" if chat and item.id == chat.id else "tertiary",
                    on_click=_open_chat,
                    args=(store, item.id),
                    width="stretch",
                )
                choice = st.menu_button(
                    "",
                    ["Rename", "Delete"],
                    key=f"menu-{item.id}",
                    icon=":material/more_horiz:",
                    type="tertiary",
                )
            if choice == "Rename":
                _rename_dialog(store, item.id, item.title)
            elif choice == "Delete":
                _delete_dialog(store, item.id, item.title)
        st.divider()
        if version:
            st.caption(f"Configuration: {version}")
        if st.button("Close app", icon=":material/power_settings_new:", key="close"):
            st.session_state["closed"] = True
            st.rerun()


def _source(source: SourceView) -> None:
    st.markdown(f":blue-badge[{source.label}] **{friendly_location(source.location)}**")
    if source.heading:
        st.caption(source.heading)
    st.text(source.text)


def show_answer(view: AnswerView, details: RetrievalDetails) -> None:
    if view.insufficient:
        st.info(
            "The lecture notes available to the assistant do not contain enough evidence "
            "to answer this fully. Check your notes or ask your lecturer."
        )
    st.markdown(badge_citations(view.text))
    for warning in view.warnings:
        st.warning(warning, icon=":material/warning:")
    if view.cited:
        with st.expander(f"Slides to check ({len(view.cited)})", icon=":material/menu_book:"):
            for source in view.cited:
                _source(source)
    with st.expander("How this was answered", icon=":material/search:"):
        st.caption("Every slide the search returned, in rank order, and how the answer was made.")
        st.table(details.rows)
        for fact in details.facts:
            st.caption(fact)
        if view.uncited:
            st.markdown("**Slides searched but not used**")
            for source in view.uncited:
                _source(source)


def _save_feedback(store: ChatStore | None, writer: TraceWriter, chat: Chat, turn: dict) -> None:
    trace_id = turn["trace_id"]
    turn["rating"] = st.session_state.get(f"rate-{trace_id}")
    turn["note"] = (st.session_state.get(f"note-{trace_id}") or "").strip()
    rating = {0: "down", 1: "up"}.get(turn["rating"])
    if not writer.write_feedback(trace_id, turn["boxes"]["question"], rating, turn["note"]):
        st.toast("Your rating could not be saved.", icon=":material/error:")
    _save(store, chat, touch=False)


def _feedback(store: ChatStore | None, writer: TraceWriter, chat: Chat, turn: dict) -> None:
    args = (store, writer, chat, turn)
    st.feedback(
        "thumbs",
        key=f"rate-{turn['trace_id']}",
        default=turn["rating"],
        on_change=_save_feedback,
        args=args,
    )
    if turn["rating"] == 0:
        st.text_input(
            "What was wrong? (optional, saved on this computer only)",
            value=turn["note"],
            key=f"note-{turn['trace_id']}",
            max_chars=500,
            on_change=_save_feedback,
            args=args,
        )


def _detail_boxes(prefix: str = "", suffix: str = "", values: dict | None = None) -> None:
    """Background, earlier parts, figure and marks: for a new question or an edited one."""

    def options(key: str, empty):  # a preset value only when editing
        name = {"key": f"{prefix}{key}{suffix}"}
        return name if values is None else {**name, "value": values.get(key, empty)}

    st.text_area(
        "Background",
        max_chars=MAX_QUESTION_CHARS,
        height=80,
        help="The scenario or case that comes before the question.",
        **options("background", ""),
    )
    st.text_area(
        "Earlier parts",
        max_chars=MAX_QUESTION_CHARS,
        height=80,
        placeholder="(i) …\n(ii) …",
        help="The earlier parts of the same question, one per line.",
        **options("earlier", ""),
    )
    st.text_area(
        "Figure or table details",
        max_chars=MAX_QUESTION_CHARS,
        height=80,
        help="Describe the figure in words, or type the table's values row by row.",
        **options("figure", ""),
    )
    st.number_input(
        "Marks",
        min_value=0.0,
        max_value=100.0,
        step=1.0,
        format="%g",
        help="Sets how detailed the answer should be.",
        **{"value": None, **options("marks", None)},
    )


def _edit_form(store: ChatStore | None, turn: dict, subjects: dict[str, str]) -> None:
    tid = turn["id"]
    choices = [ALL_SUBJECTS, *subjects]
    with st.form(f"edit-{tid}", border=False):
        st.text_area(
            "Edit question",
            value=turn["boxes"]["question"],
            max_chars=MAX_QUESTION_CHARS,
            key=f"edit-question-{tid}",
        )
        st.selectbox(
            "Subject",
            choices,
            index=choices.index(turn["subject"]) if turn["subject"] in choices else 0,
            format_func=lambda s: _subject_name(s, subjects),
            key=f"edit-subject-{tid}",
        )
        with st.expander("Details", expanded=any(turn["boxes"][k] for k in DETAILS)):
            _detail_boxes("edit-", f"-{tid}", {**turn["boxes"], "marks": turn["marks"]})
        with st.container(horizontal=True):
            st.form_submit_button(
                "Ask again", type="primary", on_click=_finish_edit, args=(store, tid)
            )
            st.form_submit_button("Cancel", on_click=_start_edit, args=(None,))


def _show_question(
    store: ChatStore | None, chat: Chat, turn: dict, subjects: dict[str, str]
) -> None:
    with st.chat_message("user", avatar=":material/person:"):
        if st.session_state["editing"] == turn["id"]:
            _edit_form(store, turn, subjects)
            return
        boxes = turn["boxes"]
        st.text(boxes["question"])
        about = [_subject_name(turn["subject"], subjects)]
        if turn["marks"] is not None:
            about.append(f"{turn['marks']:g} marks")
        names = {"background": "background", "earlier": "earlier parts", "figure": "figure details"}
        about += [f"with {names[k]}" for k in DETAILS if boxes[k].strip()]
        with st.container(horizontal=True, gap="small", vertical_alignment="center"):
            st.caption(" · ".join(about), width="content")
            st.button(
                "Edit",
                key=f"edit-open-{turn['id']}",
                icon=":material/edit:",
                type="tertiary",
                on_click=_start_edit,
                args=(turn["id"],),
            )
            if st.button(
                "Delete", key=f"delete-{turn['id']}", icon=":material/delete:", type="tertiary"
            ):
                _delete_dialog(store, chat.id, boxes["question"], turn["id"])


def _show_reply(store: ChatStore | None, writer: TraceWriter | None, chat: Chat, turn: dict):
    for notice in turn["notices"]:
        st.warning(notice, icon=":material/image:")
    if turn["view"] is not None:
        show_answer(view_from_dict(turn["view"]), RetrievalDetails(**turn["details"]))
        if writer is not None:
            _feedback(store, writer, chat, turn)
        return
    if turn["error"]:
        st.error(turn["error"])
    else:
        st.caption("Stopped before the answer was finished.")
    st.button(
        "Try again",
        key=f"retry-{turn['id']}",
        icon=":material/refresh:",
        on_click=_retry,
        args=(turn["id"],),
    )


def _subject_name(subject: str, subjects: dict[str, str]) -> str:
    if subject == ALL_SUBJECTS:
        return "All subjects"
    return SHORT_NAMES.get(subject, subjects.get(subject, subject))


def _show_welcome(store: ChatStore | None, subjects: dict[str, str]) -> None:
    st.title("What are you studying?")
    st.markdown("Answers come from your own lecture notes, with the slides to check them against.")
    subject = st.session_state["subject"]
    examples = [
        (sid, text) for sid, text in EXAMPLES if sid in subjects and subject in (ALL_SUBJECTS, sid)
    ]
    columns = st.columns(2)
    for i, (sid, text) in enumerate(examples):
        columns[i % 2].button(
            text,
            key=f"example-{sid}-{i}",
            on_click=_ask_example,
            args=(store, sid, text),
            width="stretch",
        )


def _message_box(store: ChatStore | None, subjects: dict[str, str]) -> None:
    """Not locked while an answer is written: Streamlit's own Stop (top right) ends a run
    without redrawing the page, which would leave the box locked."""
    state = st.session_state
    with st.bottom:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.segmented_control(
                "Subject",
                [ALL_SUBJECTS, *subjects],
                format_func=lambda s: _subject_name(s, subjects),
                required=True,
                key="subject",
                label_visibility="collapsed",
                width="content",
            )
            filled = state.get("marks") is not None or any(state.get(k) for k in DETAILS)
            with st.popover(
                "Details added" if filled else "Add details",
                icon=":material/check:" if filled else ":material/add:",
                key="details",
            ):
                st.caption("The assistant sees only what is typed. It cannot see your paper.")
                _detail_boxes()
    # Not inside st.bottom: only a chat input that Streamlit places at the bottom itself makes
    # the page follow new answers.
    st.chat_input(
        "Ask about your lecture notes",
        max_chars=MAX_QUESTION_CHARS,
        key="prompt",
        on_submit=_send,
        args=(store,),
    )
    with st.bottom:
        st.caption(
            "Each question is answered on its own, so write it in full. "
            "Check the slides, and check every calculation."
        )


def _answer(
    answer_fn: AnswerFn,
    turn: dict,
    writer: TraceWriter | None,
    retrieval_version: str | None,
) -> None:
    """Answer one question and store the result, or a plain error, in its turn."""
    boxes = turn["boxes"]
    composed = compose_question(**boxes)
    question = composed.question
    if len(question) > MAX_QUESTION_CHARS:
        turn["error"] = (
            f"The question and its details hold {len(question):,} characters in total. "
            f"Please edit them to {MAX_QUESTION_CHARS:,} or fewer."
        )
        return
    turn["error"] = None
    turn["notices"] = []
    if missing_figure(boxes["question"], boxes["background"], boxes["figure"]):
        turn["notices"] = [
            "Your question names a figure or table, which the assistant cannot see. If its "
            "details are not in your text, press Edit and add them under “Figure or table "
            "details”."
        ]
    subject_id = None if turn["subject"] == ALL_SUBJECTS else turn["subject"]
    trace_id = new_trace_id()
    live = LiveAnswer()
    try:
        answer = answer_fn(
            question, subject_id, turn["marks"], retrieval_query=composed.search, on_stream=live
        )
    except Exception as exc:  # shown plainly; full trace goes to the developer log
        log.exception("answering failed")
        if writer is not None:
            writer.write(error_trace(question, subject_id, exc, trace_id=trace_id))
        turn["error"] = describe_error(exc)
        return
    finally:
        live.clear()
    trace = answer_trace(answer, trace_id=trace_id, retrieval_config_version=retrieval_version)
    written = writer.write(trace) if writer is not None else False
    turn["trace_id"] = trace_id
    turn["view"] = asdict(present(answer))
    turn["details"] = asdict(retrieval_details(answer, trace, trace_id if written else None))


def render(
    answer_fn: AnswerFn,
    subjects: dict[str, str],
    version: str | None = None,
    writer: TraceWriter | None = None,
    retrieval_version: str | None = None,
    store: ChatStore | None = None,
) -> None:
    state = st.session_state
    if state.get("closed"):
        st.success("AI-ANSWERME is closed. You can close this tab.")
        _exit_soon()
        return
    for key, value in (("chat", None), ("editing", None), ("subject", ALL_SUBJECTS)):
        state.setdefault(key, value)
    chat = state["chat"]
    # Taken once: if the student stops this run, the question is not asked again by itself.
    job = _find(chat, state.pop("job", None))
    _sidebar(store, version)
    place = None
    welcome = st.empty()
    if chat is None:
        with welcome.container():
            _show_welcome(store, subjects)
    else:
        welcome.empty()  # now, or the examples stay visible until the first answer is done
        for turn in chat.turns:
            _show_question(store, chat, turn, subjects)
            if state["editing"] == turn["id"]:
                continue
            with st.chat_message("assistant", avatar=":material/school:"):
                if turn is job:
                    place = st.container()
                else:
                    _show_reply(store, writer, chat, turn)
    _message_box(store, subjects)
    if place is not None:
        with place:
            _answer(answer_fn, job, writer, retrieval_version)
        _save(store, chat)
        st.rerun()  # draws the stored answer


def run_app(
    load: Callable[[], tuple],
    subjects: dict[str, str],
    writer: TraceWriter | None = None,
    store: ChatStore | None = None,
) -> None:
    """Load the answerer (``load`` returns (answerer, config_version, retrieval_version)),
    then show the page.

    A failed load (e.g. Ollama down while the search index starts) shows a plain message;
    st.cache_resource does not cache the failure, so reloading the page retries."""
    try:
        answerer, version, retrieval_version = load()
    except Exception as exc:  # shown plainly; full trace goes to the developer log
        log.exception("could not start the assistant")
        st.error(describe_error(exc))
        return

    def answer_fn(q, s, m, retrieval_query=None, on_stream=None):
        return answerer.answer(q, s, m, retrieval_query=retrieval_query, on_stream=on_stream)

    render(answer_fn, subjects, version, writer, retrieval_version, store)


def main() -> None:
    st.set_page_config(page_title="AI-ANSWERME", page_icon=":material/school:", layout="centered")
    path = config_path(sys.argv[1:])
    args = sys.argv[1:]
    run_app(lambda: load_answerer(str(path)), load_subjects(), trace_writer(args), chat_store(args))


if __name__ == "__main__":
    main()
