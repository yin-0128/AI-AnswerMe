"""Per-question traces: one JSON line per answered (or failed) question.

A trace is a concise operational record for debugging a RAG answer after the fact
(CLAUDE.md §17.8): which chunks were retrieved and with what scores, which were cited,
the route, the config/prompt/retrieval/model versions, timings and token counts.

What a trace never holds: evidence text (only chunk IDs and pages), the model's reasoning,
stack traces, or secrets. The question and answer text are kept by default because the
app is local and single-user; ``include_text=False`` drops them (and the abstention
check's topic and quote) and keeps a SHA-256 of the question so repeats can be grouped.

Traces are private: ``data/traces/`` is gitignored (it holds questions about private notes).
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path

from ai_answerme.domain.answer import GeneratedAnswer

TRACE_SCHEMA = "trace-0.1"
MAX_ERROR_CHARS = 500

log = logging.getLogger(__name__)


def new_trace_id() -> str:
    return uuid.uuid4().hex


def _base(
    question: str,
    subject_id: str | None,
    trace_id: str,
    include_text: bool,
    now: datetime | None,
) -> dict:
    return {
        "schema": TRACE_SCHEMA,
        "trace_id": trace_id,
        "timestamp": (now or datetime.now(UTC)).isoformat(),
        "subject_id": subject_id,
        "question": question if include_text else None,
        "question_sha256": hashlib.sha256(question.encode("utf-8")).hexdigest(),
    }


def answer_trace(
    answer: GeneratedAnswer,
    *,
    trace_id: str,
    retrieval_config_version: str | None = None,
    include_text: bool = True,
    now: datetime | None = None,
) -> dict:
    """The trace of one answered question (including a refusal)."""
    timing = dict(answer.timing)
    cited = set(answer.cited_labels)
    check = answer.abstention_check
    if check is not None and not include_text:
        check = {k: check[k] for k in ("covered", "seconds") if k in check}
    trace = _base(answer.question, answer.subject_id, trace_id, include_text, now)
    trace.update(
        {
            "outcome": "insufficient_evidence" if answer.insufficient_evidence else "answered",
            "route": answer.route,
            "route_rule": answer.route_rule,
            "versions": {
                "config": answer.config_version,
                "prompt": answer.prompt_version,
                "retrieval": retrieval_config_version,
                "model": answer.model.get("name"),
            },
            "retrieved": [
                {
                    "label": e.label,
                    "chunk_id": e.chunk_id,
                    "source_id": e.source_id,
                    "pages": list(e.pages),
                    "rank": e.retrieval_rank,
                    "score": round(e.retrieval_score, 4),
                    "cited": e.label in cited,
                }
                for e in answer.evidence
            ],
            "answer": {
                "text": answer.text if include_text else None,
                "chars": len(answer.text),
                "cited_labels": list(answer.cited_labels),
                "invalid_labels": list(answer.invalid_labels),
                "evidence_coverage": answer.evidence_coverage,
                "truncated": timing.get("done_reason") == "length",
            },
            "abstention_check": check,
            "timing": timing,
            "tokens": {
                "prompt": timing.get("prompt_tokens"),
                "output": timing.get("output_tokens"),
                "per_second": timing.get("tokens_per_second"),
            },
        }
    )
    return trace


def error_trace(
    question: str,
    subject_id: str | None,
    error: BaseException,
    *,
    trace_id: str,
    include_text: bool = True,
    now: datetime | None = None,
) -> dict:
    """The trace of a question that failed: error type and a shortened message, no traceback."""
    trace = _base(question, subject_id, trace_id, include_text, now)
    trace.update(
        {
            "outcome": "error",
            "error": {"type": type(error).__name__, "message": str(error)[:MAX_ERROR_CHARS]},
        }
    )
    return trace


class TraceWriter:
    """Appends traces to ``<directory>/<YYYY-MM-DD>.jsonl`` (date of the trace's timestamp).

    Tracing must never break answering: a write failure is logged as a warning and
    ``write`` returns False."""

    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def write(self, trace: dict) -> bool:
        day = str(trace.get("timestamp", ""))[:10] or datetime.now(UTC).date().isoformat()
        return self._append(f"{day}.jsonl", trace)

    def write_feedback(
        self, trace_id: str, question: str, rating: str | None, note: str = ""
    ) -> bool:
        """Append the student's rating ("up", "down" or None when withdrawn) to
        ``feedback.jsonl``. The last line for a trace ID is the current one."""
        record = {
            "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
            "trace_id": trace_id,
            "question": question,
            "rating": rating,
            "note": note,
        }
        return self._append("feedback.jsonl", record)

    def _append(self, name: str, trace: dict) -> bool:
        path = self.directory / name
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(trace, ensure_ascii=False) + "\n")
        except OSError as exc:
            log.warning("could not write trace %s to %s: %s", trace.get("trace_id"), path, exc)
            return False
        return True
