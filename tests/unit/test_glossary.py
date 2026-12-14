"""Course glossary for search (retrieval-design.md §5k): matching, expansion and loading."""

from __future__ import annotations

import json

import pytest

from ai_answerme.domain.corpus import Chunk
from ai_answerme.retrieval.bm25 import ScoredChunk
from ai_answerme.retrieval.glossary import (
    MAX_ENTRIES,
    Glossary,
    GlossaryError,
    GlossaryRetriever,
    load_glossary,
    normalise,
)


def entry(eid="os-7state", subject="operating_systems", terms=None, **extra):
    data = {
        "id": eid,
        "subject_id": subject,
        "terms": terms or ["7-state process model", "two suspend states"],
        "grounding": ["operating_systems:os_notes_02#p32"],
        "origin": "notes",
        "prompted_by": [],
        "reviewed_by": "kow",
        "reviewed_on": "2026-12-14",
    }
    data.update(extra)
    return data


def write(tmp_path, entries, version="glossary-0.1"):
    path = tmp_path / "glossary.json"
    path.write_text(json.dumps({"version": version, "entries": entries}), encoding="utf-8")
    return path


def chunk(text, source="operating_systems:os_notes_02", page=32, subject="operating_systems"):
    return Chunk(
        chunk_id=f"{source}-{page}",
        subject_id=subject,
        source_id=source,
        pages=[page],
        heading_path=["Two Suspend States"],
        element_ids=[f"{source}#p{page}-e0"],
        parent_id=None,
        text=text,
        token_count=len(text.split()),
        chunking_config_version="chunk-page-0.1",
    )


GROUNDED = [chunk("Two Suspend States / Figure 3.9 Process State Transition Diagram")]


def test_normalise_treats_hyphens_slashes_and_case_alike():
    assert normalise("7-State  Process\nModel") == "7 state process model"
    assert normalise("Ready/Suspend") == "ready suspend"


def test_expand_appends_the_other_terms_of_a_matching_entry():
    g = Glossary("glossary-0.1", [entry()], "sha")
    query, fired = g.expand("Draw and label the diagram of 7-State process model.")
    assert fired == ["os-7state"]
    assert query == "Draw and label the diagram of 7-State process model.\ntwo suspend states"


def test_expand_matches_variants_of_spacing_and_hyphens():
    g = Glossary("glossary-0.1", [entry()], "sha")
    assert g.expand("Explain the 7 state process model")[1] == ["os-7state"]


def test_no_match_leaves_the_query_unchanged():
    g = Glossary("glossary-0.1", [entry()], "sha")
    question = "Explain the five-state process model."
    assert g.expand(question) == (question, [])


def test_match_needs_whole_words():
    g = Glossary("glossary-0.1", [entry(terms=["pat", "nat overload"])], "sha")
    assert g.expand("Describe the pattern of requests")[1] == []
    assert g.expand("Configure PAT on R1")[1] == ["os-7state"]


def test_terms_already_in_the_query_are_not_repeated():
    g = Glossary(
        "glossary-0.1", [entry(terms=["pat", "nat overload", "port address translation"])], "sha"
    )
    query, _ = g.expand("Configure PAT (NAT overload) on R1")
    assert query == "Configure PAT (NAT overload) on R1\nport address translation"


def test_entries_are_scoped_to_the_searched_subject():
    g = Glossary("glossary-0.1", [entry()], "sha")
    question = "Explain the 7-state process model"
    assert g.expand(question, "tcpip_internetworking") == (question, [])
    assert g.expand(question, "operating_systems")[1] == ["os-7state"]
    assert g.expand(question, None)[1] == ["os-7state"]


def test_load_reads_a_reviewed_grounded_glossary(tmp_path):
    g = load_glossary(write(tmp_path, [entry()]), "glossary-0.1", GROUNDED)
    assert g.version == "glossary-0.1"
    assert [e["id"] for e in g.entries] == ["os-7state"]
    assert len(g.sha256) == 64


@pytest.mark.parametrize(
    "bad, message",
    [
        ([entry(reviewed_by=None)], "not reviewed"),
        ([entry(terms=["only one"])], "at least two terms"),
        ([entry(grounding=[])], "grounding"),
        ([entry(), entry()], "duplicate"),
        ([entry(origin="guess")], "origin"),
        ([entry(origin="dev-gap", prompted_by=[])], "prompted_by"),
    ],
)
def test_load_refuses_entries_that_break_the_rules(tmp_path, bad, message):
    with pytest.raises(GlossaryError, match=message):
        load_glossary(write(tmp_path, bad), "glossary-0.1", GROUNDED)


def test_load_refuses_more_than_the_cap(tmp_path):
    many = [entry(eid=f"e{i}", terms=[f"term {i}", "two suspend states"]) for i in range(41)]
    assert MAX_ENTRIES == 40
    with pytest.raises(GlossaryError, match="at most 40"):
        load_glossary(write(tmp_path, many), "glossary-0.1", GROUNDED)


def test_load_refuses_a_version_mismatch(tmp_path):
    with pytest.raises(GlossaryError, match="version"):
        load_glossary(write(tmp_path, [entry()], version="glossary-0.2"), "glossary-0.1", GROUNDED)


def test_load_refuses_an_entry_whose_terms_are_not_on_its_grounding_slide(tmp_path):
    ungrounded = [chunk("Five-State Process Model / New / Ready / Running")]
    with pytest.raises(GlossaryError, match="not found on its grounding"):
        load_glossary(write(tmp_path, [entry()]), "glossary-0.1", ungrounded)


class Recorder:
    def __init__(self):
        self.queries = []

    def search(self, query, k, subject_id=None):
        self.queries.append(query)
        return [ScoredChunk(GROUNDED[0], 1.0, 1)]


def test_retriever_searches_with_the_expanded_query_and_records_it():
    base = Recorder()
    retriever = GlossaryRetriever(base, Glossary("glossary-0.1", [entry()], "sha"))
    hits = retriever.search("Draw the 7-state process model", 8, subject_id="operating_systems")
    assert base.queries == ["Draw the 7-state process model\ntwo suspend states"]
    assert hits[0].chunk is GROUNDED[0]
    assert retriever.last_glossary == {"entries": ["os-7state"], "added": "two suspend states"}


def test_retriever_passes_an_unmatched_query_through_unchanged():
    base = Recorder()
    retriever = GlossaryRetriever(base, Glossary("glossary-0.1", [entry()], "sha"))
    retriever.search("Explain thrashing", 8, subject_id="operating_systems")
    assert base.queries == ["Explain thrashing"]
    assert retriever.last_glossary is None


def test_build_retriever_wraps_the_base_with_a_glossary(tmp_path):
    from ai_answerme.retrieval.retrievers import build_retriever

    (tmp_path / "glossary").mkdir()
    write(tmp_path / "glossary", [entry()])
    cfg = {
        "type": "glossary",
        "glossary": {"version": "glossary-0.1", "file": "glossary/glossary.json"},
        "base": {"type": "bm25", "k1": 1.2, "b": 0.75},
    }
    retriever, info = build_retriever(
        cfg, GROUNDED, tmp_path / "cache", "chunk-page-0.1", processed_root=tmp_path
    )
    assert isinstance(retriever, GlossaryRetriever)
    assert info["glossary"]["version"] == "glossary-0.1"
    assert info["glossary"]["entries"] == 1
    assert len(info["glossary"]["sha256"]) == 64
    assert retriever.search("Draw the 7-state process model", 3, "operating_systems")


def test_build_retriever_needs_the_processed_root_for_a_glossary(tmp_path):
    from ai_answerme.retrieval.retrievers import build_retriever

    cfg = {
        "type": "glossary",
        "glossary": {"version": "glossary-0.1", "file": "glossary/glossary.json"},
        "base": {"type": "bm25", "k1": 1.2, "b": 0.75},
    }
    with pytest.raises(GlossaryError, match="processed_root"):
        build_retriever(cfg, GROUNDED, tmp_path, "chunk-page-0.1")


def test_report_summary_names_the_glossary_and_its_base():
    # Regression: writing a retrieval report for a glossary config raised KeyError 'k1'.
    from ai_answerme.evaluation.retrieval_eval import _retriever_summary

    cfg = {
        "type": "glossary",
        "glossary": {"version": "glossary-0.1", "file": "glossary/glossary-0.1.json"},
        "base": {"type": "dense", "embedder": {"model": "e"}},
    }
    text = _retriever_summary(cfg)
    assert "glossary-0.1" in text
    assert "dense e" in text
