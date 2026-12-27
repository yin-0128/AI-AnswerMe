"""AI-ANSWERME student app: ask a question, get a cited answer from the lecture notes.

    streamlit run src/ai_answerme/ui/streamlit_app.py
    streamlit run src/ai_answerme/ui/streamlit_app.py -- --config configs/route-0.2.json

The generation config comes from ``--config``, else the ``AI_ANSWERME_GENERATION_CONFIG``
environment variable, else ``configs/generation.json``. Streamlit calls the application
layer directly (application/answering.py, the same path as scripts/ask.py); display rules
live in ui/presenter.py. Needs Ollama running and the processed corpus in data/processed/.

Each question (or failure) is traced to ``data/traces/<date>.jsonl`` (observability/
tracing.py); ``-- --no-trace`` turns that off. The "Evidence and retrieval details" panel
under an answer shows the same record. A thumbs up or down goes to ``feedback.jsonl`` in the
same folder. Answers stay in the browser session (``st.session_state``) until it is closed.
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
from ai_answerme.ui.presenter import (
    AnswerView,
    RetrievalDetails,
    SourceView,
    as_markdown,
    badge_citations,
    describe_error,
    friendly_location,
    present,
    retrieval_details,
    short_label,
    streaming_view,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = PROJECT_ROOT / "configs/generation.json"
DEFAULT_TRACE_DIR = PROJECT_ROOT / "data/traces"
CONFIG_ENV = "AI_ANSWERME_GENERATION_CONFIG"
MAX_QUESTION_CHARS = 4000  # all question boxes together, so the prompt fits the model's context
STREAM_REFRESH_SECONDS = 0.15  # redraw the live answer at most this often
MAX_HISTORY = 30  # answers kept per browser session
ALL_SUBJECTS = "all"
BOXES = ("question", "background", "earlier", "figure")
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


def _source_body(source: SourceView) -> None:
    if source.heading:
        st.caption(source.heading)
    st.text(source.text)


def show_answer(view: AnswerView) -> None:
    with st.container(horizontal=True):
        if view.insufficient:
            st.badge("Not enough in the notes", icon=":material/help:", color="orange")
        elif view.cited:
            n = len(view.cited)
            slides = "1 slide" if n == 1 else f"{n} slides"
            st.badge(f"Based on {slides}", icon=":material/menu_book:", color="green")
        else:
            st.badge("No slides cited", icon=":material/warning:", color="orange")
        if view.seconds is not None:
            st.badge(f"{view.seconds:.0f} s", icon=":material/schedule:", color="gray")
    if view.insufficient:
        st.info(
            "The lecture notes available to the assistant do not contain enough evidence "
            "to answer this fully. Check your notes or ask your lecturer."
        )
    st.markdown(badge_citations(view.text))
    for warning in view.warnings:
        st.warning(warning, icon=":material/warning:")


def show_sources(view: AnswerView) -> None:
    if view.cited:
        st.subheader("Check these slides")
        st.caption("The answer relies on them. The labels match the ones in the answer.")
        for source in view.cited:
            with st.expander(f":blue-badge[{source.label}] {friendly_location(source.location)}"):
                _source_body(source)
    if view.uncited:
        with st.expander(
            f"Other slides searched, not used ({len(view.uncited)})", icon=":material/search:"
        ):
            for source in view.uncited:
                st.markdown(f"**{source.label}** {friendly_location(source.location)}")
                _source_body(source)


def show_details(details: RetrievalDetails) -> None:
    with st.expander("Evidence and retrieval details", icon=":material/data_object:"):
        st.caption("Every slide the search returned, in rank order, and how the answer was made.")
        st.table(details.rows)
        for fact in details.facts:
            st.caption(fact)


def _new_question() -> None:
    for key in BOXES:
        st.session_state[key] = ""
    st.session_state["marks"] = None
    st.session_state["current"] = None


def _open(index: int) -> None:
    """Show an earlier answer again, with its question back in the boxes."""
    entry = st.session_state["history"][index]
    for key in BOXES:
        st.session_state[key] = entry["boxes"][key]
    st.session_state["marks"] = entry["marks"]
    st.session_state["subject"] = entry["subject"]
    st.session_state["current"] = index


def _ask_example(subject: str, question: str) -> None:
    _new_question()
    st.session_state["question"] = question
    st.session_state["subject"] = subject
    st.session_state["ask_now"] = True


def _exit_soon() -> None:
    """End the whole program after the goodbye message has reached the browser.

    A direct exit, because Streamlit's own shutdown waits for open browser connections
    without a time limit and can hang. Nothing is lost: traces and ratings are written and
    closed as they happen."""
    threading.Timer(1.0, os._exit, args=(0,)).start()


def _sidebar(version: str | None) -> None:
    history = st.session_state["history"]
    with st.sidebar:
        st.button(
            "New question",
            key="new",
            icon=":material/edit_square:",
            on_click=_new_question,
            width="stretch",
        )
        st.subheader("This session")
        if not history:
            st.caption("Your questions appear here. Closing the page clears the list.")
        for i in reversed(range(len(history))):
            st.button(
                short_label(history[i]["boxes"]["question"]),
                key=f"open-{history[i]['id']}",
                type="primary" if i == st.session_state["current"] else "tertiary",
                on_click=_open,
                args=(i,),
                width="stretch",
            )
        st.subheader("Tips")
        st.caption("Ask one part at a time, and choose the subject.")
        st.caption("Type in any table or figure. The assistant cannot see your paper.")
        st.caption("Check every calculation. Those are the answers it gets wrong most often.")
        if version:
            st.caption(f"Configuration: {version}")
        if st.button("Close app", icon=":material/power_settings_new:", key="close"):
            st.session_state["closed"] = True
            st.rerun()


def _save_feedback(writer: TraceWriter, entry: dict) -> None:
    value = st.session_state.get(f"rate-{entry['id']}")
    entry["rating"] = value
    entry["note"] = (st.session_state.get(f"note-{entry['id']}") or "").strip()
    rating = {0: "down", 1: "up"}.get(value)
    if not writer.write_feedback(entry["id"], entry["boxes"]["question"], rating, entry["note"]):
        st.toast("Your rating could not be saved.", icon=":material/error:")


def _actions(entry: dict, writer: TraceWriter | None) -> None:
    text = as_markdown(entry["asked"], entry["view"])
    with st.container(horizontal=True, vertical_alignment="center"):
        with st.popover("Copy", icon=":material/content_copy:"):
            st.caption("Use the copy button in the corner of the box.")
            st.code(text, language=None, wrap_lines=True)
        st.download_button(
            "Save",
            text,
            file_name=f"answer-{entry['id']}.md",
            mime="text/markdown",
            icon=":material/download:",
            on_click="ignore",
        )
        if writer is not None:
            st.caption("Was this right?", width="content")
            st.feedback(
                "thumbs",
                key=f"rate-{entry['id']}",
                default=entry["rating"],
                on_change=_save_feedback,
                args=(writer, entry),
            )
    if writer is not None and entry["rating"] == 0:
        st.text_input(
            "What was wrong? (optional, saved on this computer only)",
            value=entry["note"],
            key=f"note-{entry['id']}",
            max_chars=500,
            on_change=_save_feedback,
            args=(writer, entry),
        )


def _show_entry(entry: dict, writer: TraceWriter | None) -> None:
    for notice in entry["notices"]:
        st.warning(notice, icon=":material/image:")
    with st.container(border=True):
        show_answer(entry["view"])
        _actions(entry, writer)
    show_sources(entry["view"])
    show_details(entry["details"])


def _show_examples(subject: str, subjects: dict[str, str]) -> None:
    examples = [
        (sid, text) for sid, text in EXAMPLES if sid in subjects and subject in (ALL_SUBJECTS, sid)
    ]
    if not examples:
        return
    st.markdown("**Try one of these**")
    columns = st.columns(2)
    for i, (sid, text) in enumerate(examples):
        columns[i % 2].button(
            text, key=f"example-{sid}-{i}", on_click=_ask_example, args=(sid, text), width="stretch"
        )


def _question_form() -> bool:
    with st.form("ask", border=True):
        st.text_area(
            "Question",
            max_chars=MAX_QUESTION_CHARS,
            height=96,
            key="question",
            placeholder="Type or paste your question…",
        )
        with st.expander("Part of a longer question, or uses a figure or table?"):
            st.caption("The assistant sees only what is typed here. It cannot see your paper.")
            st.text_area(
                "Background",
                max_chars=MAX_QUESTION_CHARS,
                key="background",
                help="The scenario or case that comes before the question.",
            )
            st.text_area(
                "Earlier parts",
                max_chars=MAX_QUESTION_CHARS,
                key="earlier",
                placeholder="(i) …\n(ii) …",
                help="The earlier parts of the same question, one per line.",
            )
            st.text_area(
                "Figure or table details",
                max_chars=MAX_QUESTION_CHARS,
                key="figure",
                help="Describe the figure in words, or type the table's values row by row.",
            )
        with st.container(horizontal=True, vertical_alignment="bottom"):
            st.number_input(
                "Marks (optional)",
                min_value=0.0,
                max_value=100.0,
                value=None,
                step=1.0,
                format="%g",
                key="marks",
                help="Sets how detailed the answer should be.",
                width=170,
            )
            return st.form_submit_button("Ask", type="primary", icon=":material/send:")


def _answer(
    answer_fn: AnswerFn,
    subject: str,
    writer: TraceWriter | None,
    retrieval_version: str | None,
) -> bool:
    """Answer the question in the boxes and add it to the history. False if it could not."""
    state = st.session_state
    boxes = {key: state[key] or "" for key in BOXES}
    if not boxes["question"].strip():
        st.error("Please type a question.")
        return False
    composed = compose_question(**boxes)
    if len(composed.question) > MAX_QUESTION_CHARS:
        st.error(
            f"The boxes hold {len(composed.question):,} characters in total. "
            f"Please shorten them to {MAX_QUESTION_CHARS:,} or fewer."
        )
        return False
    notices = []
    if missing_figure(boxes["question"], boxes["background"], boxes["figure"]):
        notices.append(
            "Your question names a figure or table, which the assistant cannot see. If its "
            "details are not in your text, add them under “Figure or table details” and ask "
            "again."
        )
    question = composed.question
    subject_id = None if subject == ALL_SUBJECTS else subject
    trace_id = new_trace_id()
    live = LiveAnswer()
    try:
        answer = answer_fn(
            question, subject_id, state["marks"], retrieval_query=composed.search, on_stream=live
        )
    except Exception as exc:  # shown plainly; full trace goes to the developer log
        live.clear()
        log.exception("answering failed")
        if writer is not None:
            writer.write(error_trace(question, subject_id, exc, trace_id=trace_id))
        st.error(describe_error(exc))
        return False
    live.clear()
    trace = answer_trace(answer, trace_id=trace_id, retrieval_config_version=retrieval_version)
    written = writer.write(trace) if writer is not None else False
    state["history"].append(
        {
            "id": trace_id,
            "boxes": boxes,
            "asked": question,
            "marks": state["marks"],
            "subject": subject,
            "notices": notices,
            "view": present(answer),
            "details": retrieval_details(answer, trace, trace_id if written else None),
            "rating": None,
            "note": "",
        }
    )
    del state["history"][:-MAX_HISTORY]
    state["current"] = len(state["history"]) - 1
    return True


def render(
    answer_fn: AnswerFn,
    subjects: dict[str, str],
    version: str | None = None,
    writer: TraceWriter | None = None,
    retrieval_version: str | None = None,
) -> None:
    state = st.session_state
    if state.get("closed"):
        st.success("AI-ANSWERME is closed. You can close this tab.")
        _exit_soon()
        return
    state.setdefault("history", [])
    state.setdefault("current", None)
    state.setdefault("subject", ALL_SUBJECTS)
    _sidebar(version)
    st.title("AI-ANSWERME")
    st.markdown("Answers from your own lecture notes, with the slides to check them against.")
    subject = st.segmented_control(
        "Subject",
        [ALL_SUBJECTS, *subjects],
        format_func=lambda s: (
            "All subjects" if s == ALL_SUBJECTS else SHORT_NAMES.get(s, subjects[s])
        ),
        required=True,
        key="subject",
    )
    asked = _question_form() or state.pop("ask_now", False)
    if asked:
        state["current"] = None
        if _answer(answer_fn, subject, writer, retrieval_version):
            st.rerun()  # draws the stored answer and adds it to the sidebar list
    elif state["current"] is not None:
        _show_entry(state["history"][state["current"]], writer)
    else:
        _show_examples(subject, subjects)


def run_app(
    load: Callable[[], tuple], subjects: dict[str, str], writer: TraceWriter | None = None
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

    render(answer_fn, subjects, version, writer, retrieval_version)


def main() -> None:
    st.set_page_config(page_title="AI-ANSWERME", page_icon=":material/school:", layout="centered")
    path = config_path(sys.argv[1:])
    run_app(lambda: load_answerer(str(path)), load_subjects(), trace_writer(sys.argv[1:]))


if __name__ == "__main__":
    main()
