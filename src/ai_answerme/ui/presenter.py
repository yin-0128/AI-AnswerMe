"""Turn a GeneratedAnswer into display parts for the student app.

Pure functions with no Streamlit import, so the display rules are unit-tested
(tests/unit/test_ui_presenter.py) and streamlit_app.py only lays them out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ai_answerme.domain.answer import EvidenceItem, GeneratedAnswer
from ai_answerme.generation.llm import GenerationError
from ai_answerme.retrieval.embeddings import EmbeddingError

EXCERPT_WORDS = 40

# Threat model T5: text in a slide could steer the model into writing a Markdown image, which
# the browser would fetch from an outside address when the answer is shown (a known way to leak
# data from RAG apps). Answers are shown with images and inline links as plain text. Citation
# labels such as [S1] or [S2][S3] have no URL and are untouched; raw HTML is already escaped
# by Streamlit (unsafe_allow_html is never used).
_IMAGE = re.compile(r"!\[([^\]]*)\](?:\([^)]*\)|\[[^\]]*\])")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_REF_DEF = re.compile(r"^[ \t]*\[[^\]]+\]:[ \t]*\S+.*$", re.MULTILINE)


def neutralise_links(text: str) -> tuple[str, bool]:
    """Returns (text without Markdown images, inline links or link definitions, changed)."""
    out = _IMAGE.sub(lambda m: f"[image removed: {m[1]}]" if m[1] else "[image removed]", text)
    out = _LINK.sub(lambda m: m[1], out)
    out = _REF_DEF.sub("", out)
    return out, out != text


_CODE = re.compile(r"(```.*?(?:```|$)|`[^`\n]*`)", re.DOTALL)
_CITATION = re.compile(r"\[(S\d+)\]")


def badge_citations(text: str) -> str:
    """Show citation labels such as [S1] as small coloured badges (Streamlit Markdown).

    Code is left alone, because Markdown inside it is shown literally."""
    parts = _CODE.split(text)
    return "".join(
        part if i % 2 else _CITATION.sub(r":blue-badge[\1]", part) for i, part in enumerate(parts)
    )


_NOTES = re.compile(r"^(?:\w+:)?(oosad|os|tcpip)_notes_(\d+) (slides?|pages?) (.+)$")
_NOTES_NAMES = {"oosad": "OOSAD", "os": "Operating Systems", "tcpip": "TCP/IP"}


def friendly_location(location: str) -> str:
    """ "os_notes_02 slide 9" -> "Operating Systems notes 02, slide 9"; others unchanged."""
    m = _NOTES.match(location)
    return f"{_NOTES_NAMES[m[1]]} notes {m[2]}, {m[3]} {m[4]}" if m else location


def short_label(question: str, limit: int = 30) -> str:
    """One line for the history list, cut at a word."""
    line = " ".join(question.split())
    return line if len(line) <= limit else line[:limit].rsplit(" ", 1)[0] + " …"


_THINK_OPEN = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)
STREAM_CURSOR = " ▌"


def streaming_view(partial: str) -> str:
    """The answer so far, for the live display while it is generated.

    The same link and image guard as the final answer applies (each update re-renders the
    whole text, so a link counts once it is complete), and an inline reasoning block, even
    one still open, is hidden. The final answer then replaces this view."""
    text, _ = neutralise_links(_THINK_OPEN.sub("", partial))
    return badge_citations(text.lstrip()) + STREAM_CURSOR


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
    text, removed = neutralise_links(answer.text)
    if removed:
        warnings.append("An image or link in the answer was removed and is shown as text.")
    seconds = answer.timing.get("total_seconds")
    return AnswerView(
        text=text,
        cited=[_source(e) for e in answer.cited_evidence],
        uncited=[_source(e) for e in answer.evidence if e.label not in cited_set],
        insufficient=answer.insufficient_evidence,
        warnings=warnings,
        route=answer.route,
        seconds=round(seconds, 1) if seconds is not None else None,
    )


def as_markdown(question: str, view: AnswerView) -> str:
    """The question, answer and cited slides as one Markdown text, for copying or saving."""
    lines = ["# Question", "", question, "", "# Answer", "", view.text]
    if view.warnings:
        lines += ["", *(f"> Note: {w}" for w in view.warnings)]
    if view.cited:
        lines += ["", "# Slides to check", ""]
        lines += [f"- [{s.label}] {friendly_location(s.location)}" for s in view.cited]
    return "\n".join(lines) + "\n"


def describe_error(exc: Exception) -> str:
    """A plain message for students; the full error belongs in the developer log only.

    Both Ollama clients (answer model and search embeddings) count as "Ollama is down"."""
    if isinstance(exc, (GenerationError, EmbeddingError)):
        return (
            "Ollama, which runs the answer and search models, could not be reached. Start "
            "Ollama (the desktop app or `ollama serve`), then reload the page."
        )
    return "Something went wrong while answering. The details are in the application log."


@dataclass(frozen=True)
class RetrievalDetails:
    """The "Evidence and retrieval details" panel: how this answer was produced."""

    rows: list[dict]  # one per retrieved slide, in rank order
    facts: list[str]  # route, versions, abstention check, timing, tokens, trace ID


def _seconds(value: float) -> str:
    return f"{value:.1f} s"


def retrieval_details(
    answer: GeneratedAnswer, trace: dict, trace_id: str | None = None
) -> RetrievalDetails:
    """Built from the answer's trace (observability/tracing.py), so the panel shows what the
    trace records. ``trace_id`` is shown only when the trace was written to disk."""
    locations = {e.label: e.location for e in answer.evidence}
    rows = [
        {
            "Label": r["label"],
            "Slide": locations.get(r["label"], r["chunk_id"]),
            "Rank": r["rank"],
            "Score": f"{r['score']:.3f}",
            "Cited": "yes" if r["cited"] else "",
        }
        for r in trace["retrieved"]
    ]
    facts: list[str] = []
    if trace.get("route"):
        facts.append(f"Route: {trace['route']} (rule: {trace.get('route_rule') or 'default'})")
    v = trace["versions"]
    facts.append(
        f"Versions: config {v['config']} · prompt {v['prompt']} · "
        f"retrieval {v.get('retrieval') or 'unknown'} · model {v.get('model') or 'unknown'}"
    )
    check = trace.get("abstention_check")
    if check is not None:
        if check.get("covered"):
            topic = f" ({check['topic']})" if check.get("topic") else ""
            facts.append(f"Abstention check: topic found{topic}")
        else:
            facts.append(
                "Abstention check: no excerpt covers the topic, so the model was not asked"
            )
    t = trace.get("timing", {})
    timing = []
    if t.get("retrieval_ms") is not None:
        timing.append(f"retrieval {t['retrieval_ms']:.0f} ms")
    for key, name in (
        ("check_seconds", "check"),
        ("ttft_seconds", "first token"),
        ("total_seconds", "total"),
    ):
        if t.get(key) is not None:
            timing.append(f"{name} {_seconds(t[key])}")
    if timing:
        facts.append("Timing: " + " · ".join(timing))
    tok = trace.get("tokens", {})
    if any(tok.get(k) is not None for k in ("prompt", "output")):
        rate = f" · {tok['per_second']} per second" if tok.get("per_second") is not None else ""
        facts.append(f"Tokens: prompt {tok.get('prompt')} · output {tok.get('output')}{rate}")
    if trace["answer"]["truncated"]:
        facts.append("The answer was cut off at the output limit.")
    if trace_id:
        facts.append(f"Trace ID: {trace_id}")
    return RetrievalDetails(rows, facts)
