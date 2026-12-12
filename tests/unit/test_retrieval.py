import json
from datetime import UTC, datetime

import pytest

from ai_answerme.domain.corpus import Element, SourceDocument
from ai_answerme.evaluation.retrieval_eval import (
    HeldOutSplitError,
    RetrievalPaths,
    build_query,
    run_retrieval_eval,
    write_report,
)
from ai_answerme.evaluation.retrieval_metrics import (
    labels_from_record,
    record_metrics,
    required_pages,
)
from ai_answerme.retrieval.bm25 import BM25Index, tokenize
from ai_answerme.retrieval.chunking import chunk_corpus, chunk_document

CHUNKING = {"version": "c1", "strategy": "page", "max_words": 12}
CONFIG = {
    "config_version": "r-test",
    "chunking": CHUNKING,
    "retriever": {"type": "bm25", "k1": 1.2, "b": 0.75},
    "query": {"include_parent_context": True},
    "evaluation": {"ks": [1, 2], "ndcg_k": 2, "split": "development"},
}


def _doc(subject: str, stem: str, pages: dict[int, list[tuple[str, str]]]) -> SourceDocument:
    source_id = f"{subject}:{stem}"
    elements, heading = [], []
    for page, items in pages.items():
        for order, (etype, text) in enumerate(items):
            if etype in ("title", "heading"):
                heading = [text]
            elements.append(
                Element(
                    element_id=f"{source_id}#p{page}-e{order}",
                    source_id=source_id,
                    page=page,
                    order=order,
                    type=etype,
                    text=text,
                    heading_path=list(heading),
                    extraction_method="pptx_shape" if etype != "speaker_notes" else "pptx_notes",
                    flags=["unextracted_visual"] if etype == "figure" else [],
                )
            )
    return SourceDocument(
        source_id=source_id,
        subject_id=subject,
        filename=f"{stem}.pptx",
        relative_path=f"lecture_notes/{subject}/{stem}.pptx",
        sha256="0" * 64,
        file_format="pptx",
        page_count=max(pages),
        parser="test",
        parser_config_version="t",
        ingested_at=datetime(2026, 1, 1, tzinfo=UTC),
        elements=elements,
    )


OS_DOC = _doc(
    "operating_systems",
    "os_notes_01",
    {
        1: [("title", "Process States"), ("list_item", "Ready Running Blocked states")],
        2: [("paragraph", "A blocked process waits for an event such as keyboard input")],
        3: [("title", "Round-Robin"), ("paragraph", "Uses preemption based on a clock")],
        4: [("figure", "")],  # picture only: no chunk
        5: [
            ("title", "Long"),
            ("paragraph", "one two three four five six seven eight"),
            ("paragraph", "nine ten eleven twelve thirteen fourteen"),
            ("speaker_notes", "The dispatcher switches context"),
        ],
    },
)
NET_DOC = _doc(
    "tcpip_internetworking",
    "tcpip_notes_01",
    {1: [("heading", "Subnetting"), ("paragraph", "Network 192.168.1.0/24 has a round robin")]},
)


# ------------------------------------------------------------------ chunking


def test_page_chunks_keep_provenance_and_heading_prefix():
    chunks = {c.pages[0]: c for c in chunk_document(OS_DOC, "c1", max_words=300)}
    assert sorted(chunks) == [1, 2, 3, 5]  # picture-only page 4 has nothing to index
    assert chunks[1].text == "Process States\nReady Running Blocked states"  # title not repeated
    assert chunks[2].heading_path == ["Process States"]  # inherited heading
    assert chunks[2].text.startswith("Process States\n")
    assert chunks[1].element_ids == [
        "operating_systems:os_notes_01#p1-e0",
        OS_DOC.elements[1].element_id,
    ]
    assert "[Speaker notes] The dispatcher switches context" in chunks[5].text
    assert chunks[1].parent_id is None


def test_oversized_page_split_at_element_boundaries_with_parent():
    parts = [c for c in chunk_document(OS_DOC, "c1", max_words=10) if c.pages == [5]]
    assert len(parts) == 2
    assert {p.parent_id for p in parts} == {"operating_systems:os_notes_01#p5"}
    assert all(p.text.startswith("Long\n") for p in parts)
    assert "nine" not in parts[0].text and "nine" in parts[1].text


def test_chunk_ids_deterministic_and_version_dependent():
    a = [c.chunk_id for c in chunk_corpus([OS_DOC, NET_DOC], CHUNKING)]
    b = [c.chunk_id for c in chunk_corpus([NET_DOC, OS_DOC], CHUNKING)]
    c = [c.chunk_id for c in chunk_corpus([OS_DOC, NET_DOC], {**CHUNKING, "version": "c2"})]
    assert a == b and len(set(a)) == len(a) and not set(a) & set(c)


def test_unknown_strategy_rejected():
    with pytest.raises(ValueError):
        chunk_corpus([OS_DOC], {**CHUNKING, "strategy": "magic"})


# ------------------------------------------------------------------ BM25


def test_tokenizer_keeps_technical_tokens_and_parts():
    tokens = tokenize("Assign 155.1.152.0/21 using Round-Robin, IEEE 802.11!")
    assert "155.1.152.0/21" in tokens and "152" in tokens
    assert "round-robin" in tokens and "round" in tokens and "robin" in tokens
    assert "802.11" in tokens and "ieee" in tokens


def test_bm25_ranks_matching_chunk_first_and_filters_subject():
    index = BM25Index(chunk_corpus([OS_DOC, NET_DOC], CHUNKING))
    hits = index.search("process waits keyboard input", k=3, subject_id="operating_systems")
    assert hits[0].chunk.pages == [2] and hits[0].rank == 1
    assert all(h.chunk.subject_id == "operating_systems" for h in hits)
    robin = index.search("round robin", k=5, subject_id="tcpip_internetworking")
    assert [h.chunk.source_id for h in robin] == ["tcpip_internetworking:tcpip_notes_01"]
    assert index.search("nonexistentterm", k=5) == []


# ------------------------------------------------------------------ metrics


RECORD = {
    "relevant_locations": [
        {"source_id": "s", "pages": [2, 3], "relevance": 2},
        {"source_id": "s", "pages": [3, 4], "relevance": 1},
    ]
}


def test_labels_take_highest_relevance_and_required_pages():
    labels = labels_from_record(RECORD)
    assert labels == {("s", 2): 2, ("s", 3): 2, ("s", 4): 1}
    assert required_pages(labels) == {("s", 2), ("s", 3)}
    only_partial = labels_from_record(
        {"relevant_locations": [{"source_id": "s", "pages": [9], "relevance": 1}]}
    )
    assert required_pages(only_partial) == {("s", 9)}


def test_record_metrics_hand_computed():
    labels = labels_from_record(RECORD)
    ranked = [("s", [4]), ("s", [3]), ("x", [2])]  # rel 1, rel 2, rel 0 (other source)
    pool = [("s", [1]), ("s", [2]), ("s", [3]), ("s", [4])]
    m = record_metrics(ranked, labels, pool, ks=[1, 3], ndcg_k=2)
    assert m["hit@1"] == 0.0 and m["hit@3"] == 1.0
    assert m["recall@3"] == 0.5  # page 3 of {2, 3}
    assert m["precision@1"] == 1.0 and m["precision@3"] == pytest.approx(2 / 3)
    assert m["mrr"] == 0.5
    # DCG = 1/log2(2) + 3/log2(3); ideal = 3 + 3/log2(3)
    assert m["ndcg@2"] == pytest.approx((1 + 3 / 1.5849625) / (3 + 3 / 1.5849625))


def test_record_metrics_nothing_found():
    m = record_metrics([], labels_from_record(RECORD), [("s", [2])], ks=[5], ndcg_k=5)
    assert m == {"hit@5": 0.0, "recall@5": 0.0, "precision@5": 0.0, "mrr": 0.0, "ndcg@5": 0.0}


# ------------------------------------------------------------------ runner


def _record(rid, split, subject, text, locations, context=None):
    return {
        "record_id": rid,
        "subject_id": subject,
        "dataset_split": split,
        "question_type": "short_answer",
        "question": {"text": text, "parent_context": context},
        "relevant_locations": locations,
    }


@pytest.fixture
def workspace(tmp_path):
    processed = tmp_path / "data/processed"
    for doc in (OS_DOC, NET_DOC):
        out = processed / "documents" / doc.subject_id / f"{doc.source_id.split(':')[1]}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(doc.model_dump_json(), encoding="utf-8")
    (processed / "corpus_manifest.json").write_text('{"corpus_version": "abc"}')
    os_id = OS_DOC.source_id
    records = [
        _record(
            "R1",
            "development",
            "operating_systems",
            "Process A waits for keyboard input",
            [{"source_id": os_id, "pages": [2], "relevance": 2}],
        ),
        _record(
            "R2",
            "development",
            "operating_systems",
            "Draw it.",
            [{"source_id": os_id, "pages": [4], "relevance": 2}],
            context="Round-Robin clock",
        ),
        _record(
            "R3",
            "test",
            "operating_systems",
            "held out",
            [{"source_id": os_id, "pages": [1], "relevance": 2}],
        ),
        _record("R4", "development", "oosad", "no labels yet", []),
    ]
    dataset = tmp_path / "eval-all-v0.1.jsonl"
    dataset.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return RetrievalPaths(processed, dataset, tmp_path / "reports/retrieval")


def test_build_query_includes_parent_context():
    rec = _record("R", "development", "oosad", "Sub text", [], context="Parent text")
    assert build_query(rec, True) == "Parent text\nSub text"
    assert build_query(rec, False) == "Sub text"


def test_run_eval_end_to_end(workspace):
    result = run_retrieval_eval(CONFIG, workspace)
    assert result["records"] == 2  # test split and unlabelled records excluded
    assert result["corpus_version"] == "abc"
    rows = {r["record_id"]: r for r in result["per_record"]}
    assert rows["R1"]["metrics"]["mrr"] == 1.0
    # R2's answer page is a picture-only slide: reported as unreachable, not silently ignored.
    assert rows["R2"]["unreachable_required_pages"] == ["operating_systems:os_notes_01#p4"]
    assert rows["R2"]["metrics"]["hit@2"] == 0.0
    assert result["metrics"]["mrr"] == 0.5
    assert (workspace.processed_root / "chunks/c1.jsonl").is_file()
    report = write_report(result, workspace.reports_dir)
    text = report.read_text(encoding="utf-8")
    assert "No indexed text on" in text and "| all | 2 |" in text
    assert report.with_suffix(".json").is_file()


def test_test_split_is_refused_by_default(workspace):
    with pytest.raises(HeldOutSplitError):
        run_retrieval_eval(CONFIG, workspace, split="test")
    assert run_retrieval_eval(CONFIG, workspace, split="test", allow_test=True)["records"] == 1


def test_holdout_split_is_refused_by_default(workspace):
    with pytest.raises(HeldOutSplitError, match="holdout"):
        run_retrieval_eval(CONFIG, workspace, split="holdout")


def test_pdf_heading_element_not_repeated_after_prefix():
    (chunk,) = chunk_document(NET_DOC, "c1", max_words=300)
    assert chunk.text == "Subnetting\nNetwork 192.168.1.0/24 has a round robin"
