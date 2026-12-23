"""AI-ANSWERME student app: ask a question, get a cited answer from the lecture notes.

    streamlit run src/ai_answerme/ui/streamlit_app.py
    streamlit run src/ai_answerme/ui/streamlit_app.py -- --config configs/route-0.2.json

The generation config comes from ``--config``, else the ``AI_ANSWERME_GENERATION_CONFIG``
environment variable, else ``configs/generation.json``. Streamlit calls the application
layer directly (application/answering.py, the same path as scripts/ask.py); display rules
live in ui/presenter.py. Needs Ollama running and the processed corpus in data/processed/.

Each question (or failure) is traced to ``data/traces/<date>.jsonl`` (observability/
tracing.py); ``-- --no-trace`` turns that off. The "Evidence and retrieval details" panel
under an answer shows the same record.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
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
    describe_error,
    present,
    retrieval_details,
    streaming_view,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = PROJECT_ROOT / "configs/generation.json"
DEFAULT_TRACE_DIR = PROJECT_ROOT / "data/traces"
CONFIG_ENV = "AI_ANSWERME_GENERATION_CONFIG"
MAX_QUESTION_CHARS = 4000  # all question boxes together, so the prompt fits the model's context
STREAM_REFRESH_SECONDS = 0.15  # redraw the live answer at most this often

log = logging.getLogger("ai_answerme.ui")

# (question, subject_id or None, marks or None, retrieval_query=text to search with,
# on_stream=callback or None) -> answer
AnswerFn = Callable[..., GeneratedAnswer]


class LiveAnswer:
    """Shows the answer while it is generated (``on_stream`` of the answering layer).

    Reasoning text is never shown, only a note that the model is working the problem out.
    The partial answer goes through presenter.streaming_view (link guard); the final,
    checked answer replaces it (``clear``)."""

    def __init__(self) -> None:
        self.status = st.empty()
        self.live = st.empty()
        self.text = ""
        self.thinking = False
        self.last_draw = 0.0

    def __call__(self, kind: str, piece: str) -> None:
        if kind == "thinking":
            if not self.thinking:
                self.thinking = True
                self.status.info(
                    "Working through the problem… the answer appears when the working is done."
                )
            return
        self.text += piece
        now = time.monotonic()
        if now - self.last_draw >= STREAM_REFRESH_SECONDS:
            self.last_draw = now
            self.status.empty()
            self.live.markdown(streaming_view(self.text))

    def clear(self) -> None:
        self.status.empty()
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


def _show_source(source: SourceView) -> None:
    title = f"[{source.label}] {source.location}"
    with st.expander(title):
        if source.heading:
            st.caption(source.heading)
        st.text(source.text)


def show_answer(view: AnswerView) -> None:
    if view.insufficient:
        st.info(
            "The lecture notes available to the assistant do not contain enough evidence "
            "to answer this fully. Check your notes or ask your lecturer."
        )
    st.markdown(view.text)
    for warning in view.warnings:
        st.warning(warning)
    if view.cited:
        st.subheader("Sources cited")
        for source in view.cited:
            _show_source(source)
    if view.uncited:
        st.subheader("Other evidence searched (not cited)")
        for source in view.uncited:
            _show_source(source)
    details = []
    if view.seconds is not None:
        details.append(f"answered in {view.seconds} s")
    if view.route:
        details.append(f"route: {view.route}")
    if details:
        st.caption(" · ".join(details))


def show_details(details: RetrievalDetails) -> None:
    with st.expander("Evidence and retrieval details"):
        st.caption("Every slide the search returned, in rank order, and how the answer was made.")
        st.table(details.rows)
        for fact in details.facts:
            st.caption(fact)


def render(
    answer_fn: AnswerFn,
    subjects: dict[str, str],
    version: str | None = None,
    writer: TraceWriter | None = None,
    retrieval_version: str | None = None,
) -> None:
    st.title("AI-ANSWERME")
    st.caption(
        "Answers come only from your course lecture notes, with the slides they rely on. "
        "Always check the cited slides."
    )
    options = [None, *subjects]
    with st.form("ask"):
        subject = st.selectbox(
            "Subject",
            options,
            format_func=lambda s: "All subjects" if s is None else subjects[s],
        )
        question = st.text_area(
            "Question", max_chars=MAX_QUESTION_CHARS, height=150, key="question"
        )
        with st.expander("Part of a longer question, or uses a figure or table?"):
            st.caption("The assistant sees only what is typed here. It cannot see your paper.")
            background = st.text_area(
                "Background",
                max_chars=MAX_QUESTION_CHARS,
                key="background",
                help="The scenario or case that comes before the question.",
            )
            earlier = st.text_area(
                "Earlier parts",
                max_chars=MAX_QUESTION_CHARS,
                key="earlier",
                placeholder="(i) …\n(ii) …",
                help="The earlier parts of the same question, one per line.",
            )
            figure = st.text_area(
                "Figure or table details",
                max_chars=MAX_QUESTION_CHARS,
                key="figure",
                help="Describe the figure in words, or type the table's values row by row.",
            )
        marks = st.number_input(
            "Marks (optional, sets the expected depth)",
            min_value=0.0,
            max_value=100.0,
            value=None,
            step=1.0,
        )
        submitted = st.form_submit_button("Ask")
    if version:
        st.caption(f"Configuration: {version}")
    if not submitted:
        return
    if not question or not question.strip():
        st.error("Please type a question.")
        return
    composed = compose_question(question, background, earlier, figure)
    if len(composed.question) > MAX_QUESTION_CHARS:
        st.error(
            f"The boxes hold {len(composed.question):,} characters in total. "
            f"Please shorten them to {MAX_QUESTION_CHARS:,} or fewer."
        )
        return
    if missing_figure(question, background, figure):
        st.warning(
            "Your question names a figure or table, which the assistant cannot see. If its "
            "details are not in your text, add them under “Figure or table details” and ask "
            "again."
        )
    question = composed.question
    trace_id = new_trace_id()
    with st.spinner("Answering… worked problems and diagrams can take several minutes."):
        live = LiveAnswer()
        try:
            answer = answer_fn(
                question, subject, marks, retrieval_query=composed.search, on_stream=live
            )
        except Exception as exc:  # shown plainly; full trace goes to the developer log
            live.clear()
            log.exception("answering failed")
            if writer is not None:
                writer.write(error_trace(question, subject, exc, trace_id=trace_id))
            st.error(describe_error(exc))
            return
    live.clear()
    trace = answer_trace(answer, trace_id=trace_id, retrieval_config_version=retrieval_version)
    written = writer.write(trace) if writer is not None else False
    show_answer(present(answer))
    show_details(retrieval_details(answer, trace, trace_id if written else None))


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
    st.set_page_config(page_title="AI-ANSWERME", layout="centered")
    path = config_path(sys.argv[1:])
    run_app(lambda: load_answerer(str(path)), load_subjects(), trace_writer(sys.argv[1:]))


if __name__ == "__main__":
    main()
