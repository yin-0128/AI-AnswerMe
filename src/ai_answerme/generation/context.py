"""Evidence-context assembly: retrieved chunks -> labelled evidence for the prompt.

Chunks are kept in retrieval order. Assembly stops at ``max_chunks`` or when the next chunk
would exceed ``max_words``. A lower-ranked chunk is never used to fill the gap, so the
context is a prefix of the ranking. That keeps it predictable and easy to inspect.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from ai_answerme.domain.answer import EvidenceItem
from ai_answerme.retrieval.bm25 import ScoredChunk


def format_pages(pages: Sequence[int]) -> str:
    ordered = sorted(set(pages))
    if len(ordered) > 1 and ordered == list(range(ordered[0], ordered[-1] + 1)):
        return f"{ordered[0]}-{ordered[-1]}"
    return ", ".join(str(p) for p in ordered)


def location(source_id: str, pages: Sequence[int], unit: str = "page") -> str:
    plural = "s" if len(set(pages)) > 1 else ""
    return f"{source_id} {unit}{plural} {format_pages(pages)}"


def assemble_context(
    hits: Sequence[ScoredChunk],
    max_chunks: int,
    max_words: int,
    unit_by_source: Mapping[str, str] | None = None,
) -> list[EvidenceItem]:
    units = unit_by_source or {}
    items: list[EvidenceItem] = []
    words = 0
    for hit in hits:
        if len(items) >= max_chunks:
            break
        chunk = hit.chunk
        if items and words + chunk.token_count > max_words:
            break
        words += chunk.token_count
        items.append(
            EvidenceItem(
                label=f"S{len(items) + 1}",
                chunk_id=chunk.chunk_id,
                subject_id=chunk.subject_id,
                source_id=chunk.source_id,
                pages=chunk.pages,
                location=location(chunk.source_id, chunk.pages, units.get(chunk.source_id, "page")),
                heading_path=chunk.heading_path,
                text=chunk.text,
                retrieval_rank=hit.rank,
                retrieval_score=round(float(hit.score), 6),
            )
        )
    return items


def render_evidence(items: Sequence[EvidenceItem]) -> str:
    blocks = [f"[{e.label}] {e.location}\n{e.text.strip()}" for e in items]
    return "\n\n---\n\n".join(blocks)
