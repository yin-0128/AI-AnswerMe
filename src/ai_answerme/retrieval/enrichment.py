"""Contextual chunk enrichment at index time (accuracy-strategy.md S3).

For each chunk, a local model writes one or two sentences that situate the slide in its deck
("This slide shows the process state diagram with two suspend states..."). The sentence is
prepended to the chunk text **for search only**: the index embeds "context + text", while
the chunk returned to the answer model, shown as evidence and cited is unchanged.

The prompt contains only lecture-note material: the deck title, the titles of neighbouring
slides in the same deck and the slide itself. No evaluation questions or reference answers
are used, so enrichment cannot leak answers into the corpus.

Sentences are stored in a reviewable JSONL file,
``data/processed/enrichment/<chunking_version>/<enrichment_version>.jsonl``, one row per
chunk, keyed by the SHA-256 of the chunk text. Generation is resumable: rows already in the
file are not regenerated, and a changed chunk text gets a new sentence.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ai_answerme.domain.corpus import Chunk

PROMPT_VERSION = "ctx-prompt-0.1"
MAX_SLIDE_WORDS = 400

SYSTEM = (
    "You write search context for slides from university lecture notes. Given one slide and "
    "the titles around it in the same deck, write one or two sentences (at most {max_words} "
    "words) that say what the slide covers and where it fits in the lecture. Name the "
    "concept, model, protocol, algorithm, diagram or example it shows, using the course's "
    "own terms; mention the deck's topic. Do not add facts that are not on the slide or in "
    "the titles. Output only the sentences."
)


class EnrichmentError(ValueError):
    pass


class Writer(Protocol):
    def generate(self, messages: list[dict]): ...


@dataclass
class Neighbours:
    deck_title: str
    previous: list[str] = field(default_factory=list)
    following: list[str] = field(default_factory=list)
    ids: set[str] = field(default_factory=set)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _title(chunk: Chunk) -> str:
    if chunk.heading_path:
        return chunk.heading_path[-1]
    return chunk.text.strip().splitlines()[0][:80] if chunk.text.strip() else ""


def slide_neighbours(chunks: Sequence[Chunk], n: int) -> dict[str, Neighbours]:
    """Deck title and the titles of up to ``n`` distinct slides before and after each chunk,
    within the same source document."""
    by_source: dict[str, list[Chunk]] = {}
    for c in chunks:
        by_source.setdefault(c.source_id, []).append(c)
    out: dict[str, Neighbours] = {}
    for deck in by_source.values():
        deck = sorted(deck, key=lambda c: (c.pages[0], c.chunk_id))
        deck_title = _title(deck[0])
        for i, c in enumerate(deck):
            before = [x for x in deck[:i] if x.pages[0] < c.pages[0]][-n:] if n else []
            after = [x for x in deck[i + 1 :] if x.pages[0] > c.pages[0]][:n] if n else []
            out[c.chunk_id] = Neighbours(
                deck_title,
                [_title(x) for x in before],
                [_title(x) for x in after],
                {x.chunk_id for x in before + after},
            )
    return out


def build_messages(chunk: Chunk, neighbours: Neighbours, cfg: dict) -> list[dict]:
    words = chunk.text.split()
    slide = chunk.text if len(words) <= MAX_SLIDE_WORDS else " ".join(words[:MAX_SLIDE_WORDS])
    user = "\n".join(
        [
            f"Deck: {neighbours.deck_title}",
            "Previous slides: " + ("; ".join(neighbours.previous) or "(none)"),
            "Next slides: " + ("; ".join(neighbours.following) or "(none)"),
            f"Slide {chunk.pages[0]}:",
            slide,
        ]
    )
    return [
        {"role": "system", "content": SYSTEM.format(max_words=cfg["max_words"])},
        {"role": "user", "content": user},
    ]


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def clean_context(text: str, max_words: int) -> str:
    """One paragraph, at most ``max_words`` words; refuses an empty answer."""
    words = _THINK.sub("", text or "").split()
    if not words:
        raise EnrichmentError("empty context sentence")
    return " ".join(words[:max_words])


class ContextStore:
    """Append-only JSONL of context sentences, keyed by chunk text hash."""

    def __init__(self, path: Path):
        self.path = path
        self.rows: dict[str, dict] = {}
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.rows[row["text_sha256"]] = row

    def get(self, chunk: Chunk) -> str | None:
        row = self.rows.get(text_hash(chunk.text))
        return row["context"] if row else None

    def add(self, row: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        self.rows[row["text_sha256"]] = row


def store_path(root: Path, chunking_version: str, enrichment_version: str) -> Path:
    return root / chunking_version / f"{enrichment_version}.jsonl"


def generate_contexts(
    chunks: Sequence[Chunk],
    writer: Writer,
    store: ContextStore,
    cfg: dict,
    progress: Callable[[int, int, Chunk, str], None] | None = None,
    only: set[str] | None = None,
) -> int:
    """Writes a sentence for every chunk not yet in ``store`` (restricted to the chunk ids in
    ``only`` if given; neighbours still come from the whole deck); returns how many were new."""
    neighbours = slide_neighbours(chunks, cfg.get("neighbours", 2))
    todo = [c for c in chunks if store.get(c) is None and (only is None or c.chunk_id in only)]
    for i, chunk in enumerate(todo, start=1):
        result = writer.generate(build_messages(chunk, neighbours[chunk.chunk_id], cfg))
        context = clean_context(result.text, cfg["max_words"])
        store.add(
            {
                "chunk_id": chunk.chunk_id,
                "source_id": chunk.source_id,
                "pages": chunk.pages,
                "text_sha256": text_hash(chunk.text),
                "context": context,
                "version": cfg["version"],
                "prompt_version": PROMPT_VERSION,
                "done_reason": result.stats.get("done_reason"),
            }
        )
        if progress:
            progress(i, len(todo), chunk, context)
    return len(todo)


def enriched_texts(chunks: Sequence[Chunk], store: ContextStore) -> list[str]:
    """``context + "\\n" + text`` per chunk; refuses to mix enriched and plain chunks."""
    contexts = [store.get(c) for c in chunks]
    missing = sum(x is None for x in contexts)
    if missing:
        raise EnrichmentError(
            f"{missing} of {len(chunks)} chunks are missing a context sentence in "
            f"{store.path}; run scripts/enrich_chunks.py first"
        )
    return [f"{ctx}\n{c.text}" for ctx, c in zip(contexts, chunks, strict=True)]
