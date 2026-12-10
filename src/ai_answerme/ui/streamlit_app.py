"""AI-ANSWERME student app: ask a question, get a cited answer from the lecture notes.

    streamlit run src/ai_answerme/ui/streamlit_app.py
    streamlit run src/ai_answerme/ui/streamlit_app.py -- --config configs/route-0.2.json

The generation config comes from ``--config``, else the ``AI_ANSWERME_GENERATION_CONFIG``
environment variable, else ``configs/generation.json``. Streamlit calls the application
layer directly (application/answering.py, the same path as scripts/ask.py); display rules
live in ui/presenter.py. Needs Ollama running and the processed corpus in data/processed/.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path

import streamlit as st

from ai_answerme.domain.answer import GeneratedAnswer
from ai_answerme.ui.presenter import AnswerView, SourceView, describe_error, present

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = PROJECT_ROOT / "configs/generation.json"
CONFIG_ENV = "AI_ANSWERME_GENERATION_CONFIG"
MAX_QUESTION_CHARS = 4000

log = logging.getLogger("ai_answerme.ui")

# (question, subject_id or None, marks or None) -> answer
AnswerFn = Callable[[str, "str | None", "float | None"], GeneratedAnswer]


def config_path(argv: list[str]) -> Path:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", type=Path)
    args, _ = parser.parse_known_args(argv)
    path = args.config or os.environ.get(CONFIG_ENV) or DEFAULT_CONFIG
    path = Path(path)
    return path if path.is_absolute() else PROJECT_ROOT / path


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
    answerer, _ = build(config, PROJECT_ROOT, docs)
    return answerer, config["config_version"]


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


def render(answer_fn: AnswerFn, subjects: dict[str, str], version: str | None = None) -> None:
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
        question = st.text_area("Question", max_chars=MAX_QUESTION_CHARS, height=150)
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
    with st.spinner("Answering… worked problems and diagrams can take several minutes."):
        try:
            answer = answer_fn(question.strip(), subject, marks)
        except Exception as exc:  # shown plainly; full trace goes to the developer log
            log.exception("answering failed")
            st.error(describe_error(exc))
            return
    show_answer(present(answer))


def run_app(load: Callable[[], tuple], subjects: dict[str, str]) -> None:
    """Load the answerer (``load`` returns (answerer, config_version)), then show the page.

    A failed load (e.g. Ollama down while the search index starts) shows a plain message;
    st.cache_resource does not cache the failure, so reloading the page retries."""
    try:
        answerer, version = load()
    except Exception as exc:  # shown plainly; full trace goes to the developer log
        log.exception("could not start the assistant")
        st.error(describe_error(exc))
        return
    render(lambda q, s, m: answerer.answer(q, s, m), subjects, version)


def main() -> None:
    st.set_page_config(page_title="AI-ANSWERME", layout="centered")
    path = config_path(sys.argv[1:])
    run_app(lambda: load_answerer(str(path)), load_subjects())


if __name__ == "__main__":
    main()
