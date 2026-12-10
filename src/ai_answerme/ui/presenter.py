"""Turn a GeneratedAnswer into display parts for the student app.

Pure functions with no Streamlit import, so the display rules are unit-tested
(tests/unit/test_ui_presenter.py) and streamlit_app.py only lays them out.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ai_answerme.domain.answer import EvidenceItem, GeneratedAnswer
from ai_answerme.generation.llm import GenerationError
from ai_answerme.retrieval.embeddings import EmbeddingError

EXCERPT_WORDS = 40


@dataclass(frozen=True)
class SourceView:
    label: str  # citation label used in the answer text, e.g. "S2"
    location: str  # e.g. "os_notes_02 slide 9"
    heading: str  # heading path joined with " > " ("" if none)
    excerpt: str  # first words of the text, for the collapsed view
    text: str  # full chunk text shown to the model


@dataclass(frozen=True)
class AnswerView:
    text: str  # answer with its [S1] labels kept, so readers can match them to sources
    cited: list[SourceView]  # in order of first citation
    uncited: list[SourceView]  # supplied to the model but not cited
    insufficient: bool  # the model said the notes do not contain enough evidence
    warnings: list[str] = field(default_factory=list)
    route: str | None = None
    seconds: float | None = None  # generation time


def _source(item: EvidenceItem) -> SourceView:
    words = item.text.split()
    excerpt = item.text if len(words) <= EXCERPT_WORDS else " ".join(words[:EXCERPT_WORDS]) + " …"
    return SourceView(item.label, item.location, " > ".join(item.heading_path), excerpt, item.text)


def present(answer: GeneratedAnswer) -> AnswerView:
    cited_set = set(answer.cited_labels)
    warnings: list[str] = []
    if answer.invalid_labels:
        warnings.append(
            "The answer cites sources that were not supplied: "
            f"{', '.join(answer.invalid_labels)}. Treat those statements with care."
        )
    if not answer.cited_labels and not answer.insufficient_evidence:
        warnings.append(
            "This answer does not cite any lecture-note source. Check it against your notes."
        )
    if answer.timing.get("done_reason") == "length":
        warnings.append("The answer was cut off before it finished (output length limit).")
    seconds = answer.timing.get("total_seconds")
    return AnswerView(
        text=answer.text,
        cited=[_source(e) for e in answer.cited_evidence],
        uncited=[_source(e) for e in answer.evidence if e.label not in cited_set],
        insufficient=answer.insufficient_evidence,
        warnings=warnings,
        route=answer.route,
        seconds=round(seconds, 1) if seconds is not None else None,
    )


def describe_error(exc: Exception) -> str:
    """A plain message for students; the full error belongs in the developer log only.

    Both Ollama clients (answer model and search embeddings) count as "Ollama is down"."""
    if isinstance(exc, (GenerationError, EmbeddingError)):
        return (
            "Ollama, which runs the answer and search models, could not be reached. Start "
            "Ollama (the desktop app or `ollama serve`), then reload the page."
        )
    return "Something went wrong while answering. The details are in the application log."
