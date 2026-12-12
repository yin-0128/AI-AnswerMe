"""Parent-child (small-to-big) retrieval: search small child chunks, return their page."""

import json

import pytest

from ai_answerme.retrieval.chunking import child_chunks, chunk_corpus, chunk_document
from ai_answerme.retrieval.retrievers import DenseIndex, ParentChildRetriever, build_retriever

from .test_dense_retrieval import FakeEmbedder
from .test_retrieval import CHUNKING, CONFIG, NET_DOC, OS_DOC, _doc, workspace  # noqa: F401

CHILDREN = {"version": "child-t", "min_words": 8, "max_words": 80}

# Page 1 mixes two topics; page 2 is about one of them only.
MIXED_DOC = _doc(
    "operating_systems",
    "os_notes_02",
    {
        1: [
            ("title", "Overview"),
            (
                "paragraph",
                "deadlock needs mutual exclusion hold and wait no preemption circular wait",
            ),
            ("paragraph", "paging divides memory into frames and pages of equal size"),
        ],
        2: [("title", "Memory"), ("paragraph", "segmentation uses variable size segments")],
    },
)


def _children(doc, min_words=8, max_words=80, page_max=300):
    parents = chunk_document(doc, "c1", max_words=page_max)
    return parents, child_chunks(doc, parents, "child-t", min_words, max_words)


# ------------------------------------------------------------------ child chunks


def test_children_split_page_at_element_boundaries_and_link_to_parent():
    parents, children = _children(OS_DOC)
    page5 = next(p for p in parents if p.pages == [5])
    kids = [c for c in children if c.parent_id == page5.chunk_id]
    # "one..eight" (8 words) closes a child; "nine..fourteen" + speaker notes make the second
    assert len(kids) == 2
    assert all(k.text.startswith("Long\n") and k.pages == [5] for k in kids)
    assert "nine" not in kids[0].text and "nine" in kids[1].text
    assert "[Speaker notes] The dispatcher switches context" in kids[1].text
    assert {k.chunking_config_version for k in kids} == {"child-t"}
    assert sorted(e for k in kids for e in k.element_ids) == sorted(page5.element_ids[1:])


def test_small_trailing_group_merges_into_previous_child():
    parents, children = _children(OS_DOC, min_words=9)
    page5 = next(p for p in parents if p.pages == [5])
    kids = [c for c in children if c.parent_id == page5.chunk_id]
    # 8 + 6 words close one child; the 4-word speaker note alone is too small: merged
    assert len(kids) == 1 and "dispatcher" in kids[0].text and "one two" in kids[0].text


def test_every_parent_has_children_and_child_ids_are_new():
    parents, children = _children(OS_DOC)
    assert {c.parent_id for c in children} == {p.chunk_id for p in parents}
    ids = [c.chunk_id for c in children]
    assert len(set(ids)) == len(ids) and not set(ids) & {p.chunk_id for p in parents}
    assert ids == [c.chunk_id for c in _children(OS_DOC)[1]]  # deterministic


def test_children_of_a_split_page_point_to_the_part_holding_their_elements():
    parents, children = _children(OS_DOC, page_max=10)
    parts = {p.chunk_id: p for p in parents if p.pages == [5]}
    assert len(parts) == 2
    for child in (c for c in children if c.pages == [5]):
        assert set(child.element_ids) <= set(parts[child.parent_id].element_ids)


def test_max_words_closes_a_child_before_it_grows_too_large():
    _, children = _children(MIXED_DOC, min_words=30, max_words=14)
    page1 = [c for c in children if c.pages == [1]]
    assert len(page1) == 2  # 12 + 10 words would exceed 14, so the small last group stays


# ------------------------------------------------------------------ retriever


def _retriever(docs, fuse=False):
    parents = chunk_corpus(docs, CHUNKING | {"max_words": 300})
    kids = [k for d in docs for k in child_chunks(d, parents, "child-t", 8, 80)]
    emb = FakeEmbedder()
    child_index = DenseIndex(kids, emb.embed([c.text for c in kids]), emb)
    page_index = DenseIndex(parents, emb.embed([c.text for c in parents]), emb) if fuse else None
    return parents, ParentChildRetriever(child_index, parents, candidates=50, page_index=page_index)


def test_parent_child_returns_page_chunks_once_each_with_best_child_score():
    parents, retriever = _retriever([MIXED_DOC, NET_DOC])
    hits = retriever.search("paging frames pages equal size", 5, "operating_systems")
    assert hits[0].chunk.pages == [1] and hits[0].chunk in parents
    assert [h.rank for h in hits] == list(range(1, len(hits) + 1))
    assert len({h.chunk.chunk_id for h in hits}) == len(hits) == 2  # two pages, no duplicates
    assert all(h.chunk.subject_id == "operating_systems" for h in hits)
    assert hits[0].score >= hits[1].score


def test_parent_child_respects_k():
    _, retriever = _retriever([OS_DOC])
    assert len(retriever.search("process", 2, "operating_systems")) == 2


def test_fused_variant_ranks_pages_from_both_rankings():
    parents, retriever = _retriever([MIXED_DOC], fuse=True)
    hits = retriever.search("segmentation variable size segments", 2, "operating_systems")
    assert hits[0].chunk.pages == [2] and all(h.chunk in parents for h in hits)


def test_build_retriever_parent_child_needs_documents_and_caches_children(tmp_path):
    cfg = {
        "type": "parent_child",
        "children": CHILDREN,
        "candidates": 50,
        "fuse_with_parent": False,
        "base": {"type": "dense", "embedder": {"runtime": "ollama", "model": "fake-embed"}},
    }
    parents = chunk_corpus([MIXED_DOC], CHUNKING | {"max_words": 300})
    with pytest.raises(ValueError):
        build_retriever(cfg, parents, tmp_path, "c1", FakeEmbedder())
    retriever, info = build_retriever(
        cfg, parents, tmp_path, "c1", FakeEmbedder(), documents=[MIXED_DOC]
    )
    assert info["children"]["count"] == 3 and info["children"]["version"] == "child-t"
    assert (tmp_path / "fake-embed" / "c1+child-t.npz").is_file()
    hits = retriever.search("deadlock circular wait", 1, "operating_systems")
    assert hits[0].chunk.pages == [1]


def test_retrieval_eval_runs_parent_child_and_reports_pages(workspace):  # noqa: F811
    from ai_answerme.evaluation.retrieval_eval import run_retrieval_eval, write_report

    cfg = {
        **CONFIG,
        "config_version": "r-pc",
        "retriever": {
            "type": "parent_child",
            "children": CHILDREN,
            "candidates": 50,
            "fuse_with_parent": True,
            "base": {"type": "dense", "embedder": {"runtime": "ollama", "model": "fake-embed"}},
        },
    }
    result = run_retrieval_eval(cfg, workspace, embedder=FakeEmbedder())
    assert result["records"] == 2 and result["retriever_info"]["children"]["count"] > 0
    page_ids = {json.loads(line)["chunk_id"] for line in _chunk_lines(workspace)}
    for row in result["per_record"]:
        assert all(hit["chunk_id"] in page_ids for hit in row["retrieved"])
    assert "parent-child" in write_report(
        result, workspace.processed_root.parent / "rep"
    ).read_text(encoding="utf-8")


def _chunk_lines(ws):
    path = ws.processed_root / "chunks" / f"{CHUNKING['version']}.jsonl"
    return path.read_text(encoding="utf-8").splitlines()
