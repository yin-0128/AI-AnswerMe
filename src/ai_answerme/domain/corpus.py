"""Production-domain models: canonical document representation (docs/data/data-schema.md §1).

Pure data definitions. Every element keeps provenance back to its source file and page/slide.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CANONICAL_SCHEMA_VERSION = "canonical-doc/0.1"

SubjectId = Literal["tcpip_internetworking", "oosad", "operating_systems"]
FileFormat = Literal["pdf", "pptx"]
ElementType = Literal[
    "title",
    "heading",
    "paragraph",
    "list_item",
    "table",
    "figure",
    "caption",
    "code",
    "equation",
    "speaker_notes",
]
ExtractionMethod = Literal[
    "docling",
    "ocr",
    "pptx_shape",
    "pptx_table",
    "pptx_smartart",
    "pptx_notes",
]

# Element flags (open vocabulary, documented in data-schema.md):
#   unextracted_visual  picture/chart/diagram whose content is not available as text
#   hidden_slide        slide is hidden in the presentation
#   deduplicated        an identical element on the same page was removed
#   low_text / zero_text are page-level flags, reported in PageSummary


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Element(_Strict):
    element_id: str
    source_id: str
    page: int = Field(ge=1)
    order: int = Field(ge=0)
    type: ElementType
    text: str = ""
    raw_text: str | None = None
    table: list[list[str]] | None = None
    heading_path: list[str] = Field(default_factory=list)
    bbox: tuple[float, float, float, float] | None = None
    extraction_method: ExtractionMethod
    flags: list[str] = Field(default_factory=list)


class PageSummary(_Strict):
    page: int = Field(ge=1)
    chars: int = Field(ge=0)
    elements: int = Field(ge=0)
    flags: list[str] = Field(default_factory=list)


class DroppedNote(_Strict):
    """A speaker note excluded by the relevance filter, kept for human review."""

    page: int = Field(ge=1)
    reason: str
    text: str


class SourceDocument(_Strict):
    schema_version: Literal["canonical-doc/0.1"] = CANONICAL_SCHEMA_VERSION
    source_id: str
    subject_id: SubjectId
    source_type: Literal["lecture_notes"] = "lecture_notes"
    filename: str
    relative_path: str
    sha256: str = Field(min_length=64, max_length=64)
    file_format: FileFormat
    page_count: int = Field(ge=0)
    parser: str
    parser_config_version: str
    ingested_at: datetime
    elements: list[Element] = Field(default_factory=list)
    pages: list[PageSummary] = Field(default_factory=list)
    dropped_notes: list[DroppedNote] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class Chunk(_Strict):
    """A retrievable unit built from consecutive elements of one source (data-schema.md §1.3)."""

    chunk_id: str
    subject_id: SubjectId
    source_id: str
    pages: list[int] = Field(min_length=1)
    heading_path: list[str] = Field(default_factory=list)
    element_ids: list[str] = Field(min_length=1)
    parent_id: str | None = None
    text: str
    token_count: int = Field(ge=0)
    chunking_config_version: str
