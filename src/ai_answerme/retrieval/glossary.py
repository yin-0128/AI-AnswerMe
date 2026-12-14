"""Course glossary for search (retrieval-design.md §5k).

A small, fixed, owner-reviewed list of names that mean the same thing in this course, for
example "7-state process model" and "two suspend states" (the slide with the 7-state diagram
never uses that name). When a search query contains a term of an entry, the entry's other
terms are appended to the **search query only**. They are never shown to the answer model,
cited or returned as evidence, so the evidence policy is unchanged.

Unlike LLM query expansion or rewriting (generation-design.md §3c, retrieval-design.md
§5f/§5g), nothing is generated at question time: the same question always searches the same
way, and a question with no glossary term searches exactly as before.

Loading enforces the plan's rules: every entry is reviewed, grounded (one of its terms appears
word for word on a grounding slide), has a known origin, and the list has at most 40 entries.
The glossary file is private (data/processed/glossary/); reports record its SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from ai_answerme.domain.corpus import Chunk
from ai_answerme.retrieval.bm25 import ScoredChunk

MAX_ENTRIES = 40
ORIGINS = {"notes", "dev-gap"}


class GlossaryError(ValueError):
    """The glossary file breaks a §5k rule; the run must not start."""


def normalise(text: str) -> str:
    """Lower case; hyphens, slashes and underscores as spaces; single spaces."""
    text = re.sub(r"[-_/]", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def _contains(haystack: str, term: str) -> bool:
    """Whole-word match of a normalised term in normalised text."""
    pattern = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
    return re.search(pattern, haystack) is not None


@dataclass
class Glossary:
    version: str
    entries: list[dict]
    sha256: str

    def expand(self, query: str, subject_id: str | None = None) -> tuple[str, list[str]]:
        """Returns (search query, ids of the entries that fired). With no match the query is
        returned unchanged. ``subject_id`` limits the entries to that subject (None: all)."""
        text = normalise(query)
        fired, added = [], []
        for e in self.entries:
            if subject_id is not None and e["subject_id"] != subject_id:
                continue
            terms = [normalise(t) for t in e["terms"]]
            if not any(_contains(text, t) for t in terms):
                continue
            fired.append(e["id"])
            for original, norm in zip(e["terms"], terms, strict=True):
                if not _contains(text, norm) and original not in added:
                    added.append(original)
        if not added:
            return query, fired
        return f"{query}\n{'; '.join(added)}", fired


def load_glossary(path: Path, version: str, chunks: list[Chunk]) -> Glossary:
    """Reads and checks a glossary file. ``chunks`` are the page chunks, used to check each
    entry's grounding. Raises GlossaryError on any broken rule."""
    raw = Path(path).read_bytes()
    data = json.loads(raw.decode("utf-8"))
    if data.get("version") != version:
        raise GlossaryError(f"glossary version {data.get('version')!r}, config wants {version!r}")
    entries = data.get("entries") or []
    if len(entries) > MAX_ENTRIES:
        raise GlossaryError(f"{len(entries)} entries; the plan allows at most {MAX_ENTRIES}")
    text_by_page: dict[str, str] = {}
    for c in chunks:
        for p in c.pages:
            key = f"{c.source_id}#p{p}"
            text_by_page[key] = text_by_page.get(key, "") + " " + normalise(c.text)
    seen = set()
    for e in entries:
        eid = e.get("id")
        if not eid or eid in seen:
            raise GlossaryError(f"missing or duplicate entry id: {eid!r}")
        seen.add(eid)
        if len(e.get("terms") or []) < 2:
            raise GlossaryError(f"{eid}: an entry needs at least two terms")
        if not e.get("reviewed_by"):
            raise GlossaryError(f"{eid}: not reviewed (reviewed_by is empty)")
        if e.get("origin") not in ORIGINS:
            raise GlossaryError(f"{eid}: origin must be one of {sorted(ORIGINS)}")
        if e["origin"] == "dev-gap" and not e.get("prompted_by"):
            raise GlossaryError(f"{eid}: a dev-gap entry must list the records in prompted_by")
        grounding = e.get("grounding") or []
        if not grounding:
            raise GlossaryError(f"{eid}: grounding is empty")
        terms = [normalise(t) for t in e["terms"]]
        if not any(_contains(text_by_page.get(loc, ""), t) for loc in grounding for t in terms):
            raise GlossaryError(f"{eid}: terms not found on its grounding slides {grounding}")
    return Glossary(version, entries, hashlib.sha256(raw).hexdigest())


class GlossaryRetriever:
    """Searches ``base`` with the glossary-expanded query. ``last_glossary`` holds what the
    latest search added (None when nothing fired), for reports and diagnostics."""

    def __init__(self, base, glossary: Glossary):
        self.base = base
        self.glossary = glossary
        self.last_glossary: dict | None = None

    def search(self, query: str, k: int, subject_id: str | None = None) -> list[ScoredChunk]:
        expanded, fired = self.glossary.expand(query, subject_id)
        self.last_glossary = (
            {"entries": fired, "added": expanded[len(query) + 1 :]} if expanded != query else None
        )
        return self.base.search(expanded, k, subject_id=subject_id)
