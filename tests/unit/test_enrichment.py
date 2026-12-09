"""Contextual chunk enrichment (accuracy-strategy.md S3), no Ollama needed."""

import json

import pytest

from ai_answerme.generation.llm import GenerationResult
from ai_answerme.retrieval.chunking import chunk_corpus
from ai_answerme.retrieval.enrichment import (
    ContextStore,
    EnrichmentError,
    build_messages,
    clean_context,
    enriched_texts,
    generate_contexts,
    slide_neighbours,
)
from ai_answerme.retrieval.retrievers import build_retriever

from .test_dense_retrieval import FakeEmbedder
from .test_retrieval import CHUNKING, NET_DOC, OS_DOC

ENRICH = {"version": "ctx-t", "neighbours": 1, "max_words": 50}


def _chunks():
    return chunk_corpus([OS_DOC, NET_DOC], CHUNKING)


class FakeWriter:
    """Returns a fixed sentence per call and records the prompts."""

    def __init__(self, text="This slide covers the topic."):
        self.text = text
        self.prompts: list[list[dict]] = []

    def generate(self, messages):
        self.prompts.append(messages)
        return GenerationResult(self.text, {"done_reason": "stop"})

    def model_info(self):
        return {"model": "fake-writer"}


def test_prompt_has_deck_neighbour_titles_and_slide_text_only():
    chunks = _chunks()
    target = chunks[1]
    neighbours = slide_neighbours(chunks, 1)
    messages = build_messages(target, neighbours[target.chunk_id], ENRICH)
    user = messages[-1]["content"]
    assert target.text in user
    assert "Previous slides" in user and "Next slides" in user
    assert messages[0]["role"] == "system"


def test_neighbours_stay_inside_the_same_deck():
    chunks = _chunks()
    neighbours = slide_neighbours(chunks, 5)
    for c in chunks:
        deck = {x.source_id for x in chunks if x.chunk_id in neighbours[c.chunk_id].ids}
        assert deck <= {c.source_id}


def test_clean_context_keeps_one_short_paragraph():
    assert clean_context("  This slide shows X.\n\nIt is part of Y.  ", 50) == (
        "This slide shows X. It is part of Y."
    )
    assert clean_context("<think>hidden</think>Shows X.", 50) == "Shows X."
    long = " ".join(["word"] * 80)
    assert len(clean_context(long, 50).split()) == 50
    with pytest.raises(EnrichmentError):
        clean_context("   ", 50)


def test_generation_is_resumable_and_keyed_by_chunk_text(tmp_path):
    chunks = _chunks()
    store = ContextStore(tmp_path / "ctx.jsonl")
    writer = FakeWriter()
    done = generate_contexts(chunks[:2], writer, store, ENRICH)
    assert done == 2 and len(writer.prompts) == 2
    again = generate_contexts(chunks, FakeWriter(), ContextStore(tmp_path / "ctx.jsonl"), ENRICH)
    assert again == len(chunks) - 2  # the first two are not regenerated
    rows = [json.loads(x) for x in (tmp_path / "ctx.jsonl").read_text("utf-8").splitlines()]
    assert {"chunk_id", "source_id", "pages", "text_sha256", "context", "version"} <= set(rows[0])


def test_only_restricts_which_chunks_are_written(tmp_path):
    chunks = _chunks()
    store = ContextStore(tmp_path / "ctx.jsonl")
    writer = FakeWriter()
    done = generate_contexts(chunks, writer, store, ENRICH, only={chunks[2].chunk_id})
    assert done == 1 and store.get(chunks[2]) and store.get(chunks[0]) is None


def test_enriched_texts_put_the_context_first_and_refuse_missing(tmp_path):
    chunks = _chunks()
    store = ContextStore(tmp_path / "ctx.jsonl")
    generate_contexts(chunks[:1], FakeWriter("Seven-state model."), store, ENRICH)
    with pytest.raises(EnrichmentError, match="missing"):
        enriched_texts(chunks, store)
    generate_contexts(chunks, FakeWriter("Seven-state model."), store, ENRICH)
    texts = enriched_texts(chunks, store)
    assert texts[0] == "Seven-state model.\n" + chunks[0].text


def test_dense_retriever_indexes_enriched_text_but_returns_the_original_chunk(tmp_path):
    chunks = _chunks()
    root = tmp_path / "enrichment"
    store = ContextStore(root / CHUNKING["version"] / "ctx-t.jsonl")
    generate_contexts(chunks, FakeWriter("zebra"), store, ENRICH)
    emb = FakeEmbedder()
    cfg = {
        "type": "dense",
        "embedder": {"runtime": "ollama", "model": "fake-embed"},
        "enrichment": ENRICH,
    }
    index, info = build_retriever(
        cfg, chunks, tmp_path / "emb", CHUNKING["version"], emb, enrichment_root=root
    )
    assert all(t.startswith("zebra\n") for t in emb.embedded[: len(chunks)])
    hit = index.search("zebra", 1)[0]
    assert not hit.chunk.text.startswith("zebra")
    assert info["enrichment"]["version"] == "ctx-t"


def test_enrichment_without_a_root_is_refused(tmp_path):
    cfg = {
        "type": "dense",
        "embedder": {"runtime": "ollama", "model": "fake-embed"},
        "enrichment": ENRICH,
    }
    with pytest.raises(EnrichmentError):
        build_retriever(cfg, _chunks(), tmp_path, "c1", FakeEmbedder())
