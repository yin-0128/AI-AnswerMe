"""Answer and evidence models for grounded generation (docs/design/generation-design.md)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceItem(_Strict):
    """One retrieved chunk shown to the model under a citation label such as ``S1``."""

    label: str
    chunk_id: str
    subject_id: str
    source_id: str
    pages: list[int] = Field(min_length=1)
    location: str  # human-readable, e.g. "os_notes_02 slide 32"
    heading_path: list[str] = Field(default_factory=list)
    text: str
    retrieval_rank: int
    retrieval_score: float


class GeneratedAnswer(_Strict):
    question: str
    subject_id: str | None
    text: str  # model output with any reasoning block removed
    search_query: str | None = None  # text sent to retrieval (question, earlier parts, expansion)
    query_expansion: str | None = None  # search-only passage; never evidence (query_expansion.py)
    insufficient_evidence: bool
    evidence_coverage: str | None = None  # complete | partial | none (prompt answer-0.3+)
    cited_labels: list[str]  # in order of first use, only labels that exist in ``evidence``
    invalid_labels: list[str]  # cited labels that were not supplied (fabricated citations)
    evidence: list[EvidenceItem]
    model: dict
    prompt_version: str
    config_version: str
    timing: dict
    route: str | None = None  # route chosen by the question router (generation/routing.py)
    route_rule: str | None = None  # rule that matched; None = default route
    tool_calls: list[dict] = Field(default_factory=list)  # {name, arguments, result, error}
    # Pre-answer abstention check verdict (generation/abstention_check.py), if configured
    abstention_check: dict | None = None
    # Retry after a refusal the check contradicted (config abstention_check.retry_refusal):
    # {note_version, first_answer, first_timing}; None when no retry was made.
    refusal_retry: dict | None = None
    # {prompt_version, first_done_reason, first_answer, first_timing, working_chars,
    # working_trimmed}; None unless a cut-off answer was finished (generation/rescue.py).
    cutoff_rescue: dict | None = None

    @property
    def cited_evidence(self) -> list[EvidenceItem]:
        by_label = {e.label: e for e in self.evidence}
        return [by_label[label] for label in self.cited_labels]
