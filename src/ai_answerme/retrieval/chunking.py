"""Structure-aware chunking of canonical documents (docs/design/retrieval-design.md).

Baseline strategy ``page``: one chunk per page/slide, because lecture slides are small
(median ~44 words) and are the unit students and labels refer to. A page larger than
``max_words`` is split at element boundaries; the parts share ``parent_id`` = the page.
The heading path is prefixed to every chunk so that a split part keeps its topic.

Token counts are whitespace word counts: a tokenizer-independent approximation, recorded as
such. Elements with no text (unextracted visuals) are not indexed but are not lost: they
stay in the canonical document.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable

from ai_answerme.domain.corpus import Chunk, Element, SourceDocument

# A title/heading equal to the current heading is already in the prefix; repeating it would
# double its weight in lexical scoring.
SKIP_TYPES_IN_BODY = {"title", "heading"}


def word_count(text: str) -> int:
    return len(text.split())


def _chunk_id(source_id: str, element_ids: list[str], version: str) -> str:
    key = "\n".join([source_id, version, *element_ids])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _heading_prefix(heading_path: list[str]) -> str:
    return " > ".join(h for h in heading_path if h)


def _body_text(element: Element, heading_path: list[str]) -> str:
    if element.type in SKIP_TYPES_IN_BODY and [element.text] == heading_path[-1:]:
        return ""
    if element.type == "speaker_notes":
        return f"[Speaker notes] {element.text}"
    return element.text


def _pack(elements: list[Element], max_words: int) -> list[list[Element]]:
    """Group consecutive elements into parts of at most ``max_words`` (one oversized element
    becomes its own part rather than being cut mid-text)."""
    parts: list[list[Element]] = []
    current: list[Element] = []
    size = 0
    for el in elements:
        n = word_count(el.text)
        if current and size + n > max_words:
            parts.append(current)
            current, size = [], 0
        current.append(el)
        size += n
    if current:
        parts.append(current)
    return parts


def chunk_document(doc: SourceDocument, version: str, max_words: int) -> list[Chunk]:
    by_page: dict[int, list[Element]] = {}
    for el in sorted(doc.elements, key=lambda e: (e.page, e.order)):
        if el.text.strip():
            by_page.setdefault(el.page, []).append(el)

    chunks: list[Chunk] = []
    for page, elements in by_page.items():
        heading_path = next((e.heading_path for e in elements if e.heading_path), [])
        prefix = _heading_prefix(heading_path)
        parts = _pack(elements, max_words)
        parent_id = f"{doc.source_id}#p{page}" if len(parts) > 1 else None
        for part in parts:
            body = "\n".join(t for t in (_body_text(e, heading_path) for e in part) if t)
            text = f"{prefix}\n{body}".strip() if prefix else body
            element_ids = [e.element_id for e in part]
            chunks.append(
                Chunk(
                    chunk_id=_chunk_id(doc.source_id, element_ids, version),
                    subject_id=doc.subject_id,
                    source_id=doc.source_id,
                    pages=[page],
                    heading_path=list(heading_path),
                    element_ids=element_ids,
                    parent_id=parent_id,
                    text=text,
                    token_count=word_count(text),
                    chunking_config_version=version,
                )
            )
    return chunks


def _group_children(elements: list[Element], min_words: int, max_words: int) -> list[list[Element]]:
    """Consecutive groups of at least ``min_words`` and at most ``max_words`` where possible.
    A group closes once it reaches ``min_words``, or before an element would push it past
    ``max_words``. A small last group joins the previous one if the result still fits."""
    groups: list[list[Element]] = []
    current: list[Element] = []
    size = 0
    for el in elements:
        n = word_count(el.text)
        if current and size + n > max_words:
            groups.append(current)
            current, size = [], 0
        current.append(el)
        size += n
        if size >= min_words:
            groups.append(current)
            current, size = [], 0
    if current:
        last_size = sum(word_count(e.text) for e in groups[-1]) if groups else 0
        if groups and last_size + size <= max_words:
            groups[-1].extend(current)
        else:
            groups.append(current)
    return groups


def child_chunks(
    doc: SourceDocument, parents: list[Chunk], version: str, min_words: int, max_words: int
) -> list[Chunk]:
    """Small search units for parent-child (small-to-big) retrieval (retrieval-design.md §5i).

    Each parent chunk of ``doc`` (a page, or part of an oversized page) is cut at element
    boundaries into groups of about ``min_words``-``max_words`` words. A child keeps its
    parent's heading prefix and links to it through ``parent_id`` = the parent's chunk_id.
    Children are only searched: the retriever returns their parents as evidence.
    """
    by_id = {e.element_id: e for e in doc.elements}
    children: list[Chunk] = []
    for parent in (p for p in parents if p.source_id == doc.source_id):
        elements = [by_id[i] for i in parent.element_ids]
        body = [e for e in elements if _body_text(e, parent.heading_path)]
        if not body:  # a page holding only its title: search the title itself
            body = elements
        prefix = _heading_prefix(parent.heading_path)
        for group in _group_children(body, min_words, max_words):
            text_body = "\n".join(_body_text(e, parent.heading_path) or e.text for e in group)
            text = f"{prefix}\n{text_body}".strip() if prefix else text_body
            element_ids = [e.element_id for e in group]
            children.append(
                Chunk(
                    chunk_id=_chunk_id(doc.source_id, element_ids, version),
                    subject_id=doc.subject_id,
                    source_id=doc.source_id,
                    pages=list(parent.pages),
                    heading_path=list(parent.heading_path),
                    element_ids=element_ids,
                    parent_id=parent.chunk_id,
                    text=text,
                    token_count=word_count(text),
                    chunking_config_version=version,
                )
            )
    return children


def chunk_corpus(docs: Iterable[SourceDocument], config: dict) -> list[Chunk]:
    if config["strategy"] != "page":
        raise ValueError(f"unknown chunking strategy: {config['strategy']}")
    chunks: list[Chunk] = []
    for doc in sorted(docs, key=lambda d: d.source_id):
        chunks.extend(chunk_document(doc, config["version"], config["max_words"]))
    return chunks
