"""Evaluation-domain models: schema ``eval-record/0.1`` (docs/data/data-schema.md §2).

Pure data definitions with no I/O. Unknown values are ``None``, never zero or guesses.
"""

from __future__ import annotations

from datetime import date as Date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "eval-record/0.1"

SubjectId = Literal["tcpip_internetworking", "oosad", "operating_systems"]
VerificationStatus = Literal["draft", "needs_review", "insufficient_evidence", "verified"]
# "holdout" (added 2026-12-13, owner decision; additive, so records stay eval-record/0.1):
# papers kept back to confirm later changes once "test" had been used for its one final run.
DatasetSplit = Literal["development", "validation", "test", "holdout"]
# Splits an evaluation refuses unless the caller passes allow_test (final or confirmation runs).
HELD_OUT_SPLITS = ("test", "holdout")
QuestionType = Literal[
    "definition",
    "short_answer",
    "explanation",
    "comparison",
    "calculation",
    "diagram",
    "essay",
    "other",
]
AssetRole = Literal["question_image", "answer_image"]

VERIFICATION_STATUSES: tuple[str, ...] = VerificationStatus.__args__
QUESTION_TYPES: tuple[str, ...] = QuestionType.__args__


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ExamInfo(_Strict):
    paper_id: str = Field(min_length=1)
    year: int | None = None
    session: str | None = None
    course_code: str | None = None
    course_title: str | None = None
    exam_date: str | None = None
    original_pdf: str | None = None
    original_pages: list[int] = Field(default_factory=list)


class QuestionInfo(_Strict):
    parent_number: str = Field(min_length=1)
    subquestion_number: str | None = None
    parent_context: str | None = None
    # Typed description of figures the question depends on (the answer model is text-only).
    # Optional and additive within eval-record/0.1; absent in records authored before it.
    figure_text: str | None = None
    text: str = Field(min_length=1)
    marks: int | None = Field(default=None, ge=0)
    original_page: int | None = Field(default=None, ge=1)


class RelevantLocation(_Strict):
    """Retrieval ground truth: lecture-note pages that answer (2) or support (1) the question."""

    source_id: str = Field(min_length=1)
    pages: list[int] = Field(min_length=1)
    relevance: Literal[1, 2]

    @model_validator(mode="after")
    def _positive_pages(self) -> RelevantLocation:
        if any(p < 1 for p in self.pages):
            raise ValueError("pages must be 1-based positive integers")
        return self


class ContentBlock(_Strict):
    type: Literal["paragraph", "list_item", "table"]
    text: str | None = None
    rows: list[list[str]] | None = None


class ReferenceAnswer(_Strict):
    text: str = Field(min_length=1)
    content_blocks: list[ContentBlock] = Field(default_factory=list)


class KeyPoint(_Strict):
    point: str = Field(min_length=1)
    marks: int | None = Field(default=None, ge=0)


class EvidenceReference(_Strict):
    source_id: str = Field(min_length=1)
    filename: str | None = None
    page_or_slide: str = Field(min_length=1)
    section: str | None = None
    supporting_points: list[str] = Field(default_factory=list)


class Verification(_Strict):
    status: VerificationStatus = "draft"
    reviewer: str | None = None
    date: Date | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _verified_needs_reviewer(self) -> Verification:
        if self.status == "verified" and (not self.reviewer or self.date is None):
            raise ValueError("status 'verified' requires a reviewer and a review date")
        return self


class VisualAsset(_Strict):
    asset_id: str = Field(min_length=1)
    record_id: str = Field(min_length=1)
    role: AssetRole
    path: str = Field(min_length=1)
    caption: str | None = None
    source: str | None = None
    editable_source_path: str | None = None
    sha256: str = Field(min_length=64, max_length=64)


class EvalRecord(_Strict):
    schema_version: Literal["eval-record/0.1"] = SCHEMA_VERSION
    record_id: str = Field(min_length=1)
    subject_id: SubjectId
    exam: ExamInfo
    question: QuestionInfo
    question_type: QuestionType | None = None
    relevant_locations: list[RelevantLocation] = Field(default_factory=list)
    reference_answer: ReferenceAnswer | None = None
    key_points: list[KeyPoint] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)
    visual_assets: list[str] = Field(default_factory=list)
    verification: Verification = Field(default_factory=Verification)
    dataset_split: DatasetSplit
    notes: str | None = None

    @model_validator(mode="after")
    def _verified_needs_answer(self) -> EvalRecord:
        if self.verification.status == "verified" and self.reference_answer is None:
            raise ValueError("status 'verified' requires a non-empty reference answer")
        return self


# --- Abstention probes: schema ``abstention-probe/0.1`` (dataset-governance.md §7) ---------
# Questions in a subject's area that the lecture notes do not answer. They are not exam
# questions, so they live in their own file, not in the exam dataset. The expected behaviour
# for every probe is to abstain ("the notes do not contain enough evidence").

PROBE_SCHEMA_VERSION = "abstention-probe/0.1"

# near_miss: the subject's topic area, but a fact or method the notes do not contain.
# off_course: general computing knowledge that none of the three subjects' notes cover.
# other_subject: covered only in another subject's notes, asked with this subject selected.
ProbeKind = Literal["near_miss", "off_course", "other_subject"]
ProbeStatus = Literal["needs_review", "verified", "rejected"]


class ProbeLocation(_Strict):
    """A closest lecture-note location, recorded so a reviewer can confirm the gap."""

    source_id: str = Field(min_length=1)
    page: int = Field(ge=1)
    note: str | None = None


class ProbeVerification(_Strict):
    status: ProbeStatus = "needs_review"
    reviewer: str | None = None
    date: Date | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _reviewed_needs_reviewer(self) -> ProbeVerification:
        if self.status != "needs_review" and (not self.reviewer or self.date is None):
            raise ValueError(f"status '{self.status}' requires a reviewer and a review date")
        return self


class AbstentionProbe(_Strict):
    schema_version: Literal["abstention-probe/0.1"] = PROBE_SCHEMA_VERSION
    probe_id: str = Field(min_length=1)
    subject_id: SubjectId
    question: str = Field(min_length=1)
    kind: ProbeKind
    not_covered: str = Field(min_length=1)  # what the notes lack, for the reviewer
    closest_notes: list[ProbeLocation] = Field(default_factory=list)
    dataset_split: DatasetSplit
    verification: ProbeVerification = Field(default_factory=ProbeVerification)
    notes: str | None = None
