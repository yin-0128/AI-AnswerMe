import io
import json

import pytest

from ai_answerme.application.answering import QuestionAnswerer
from ai_answerme.domain.corpus import Chunk
from ai_answerme.evaluation.generation_eval import run_generation_eval, write_report
from ai_answerme.evaluation.retrieval_eval import HeldOutSplitError
from ai_answerme.generation.citations import (
    evidence_coverage,
    is_insufficient,
    parse_citations,
    strip_reasoning,
)
from ai_answerme.generation.context import assemble_context, location
from ai_answerme.generation.llm import GenerationResult, OllamaChat
from ai_answerme.generation.prompts import build_messages
from ai_answerme.retrieval.bm25 import ScoredChunk

CONFIG = {
    "config_version": "gen-test",
    "context": {"max_chunks": 3, "max_words": 100},
    "prompt_version": "answer-0.1",
    "llm": {"model": "fake"},
    "evaluation": {"split": "development"},
}


def _chunk(i: int, words: int = 10, source: str = "os_notes_02", pages=None) -> Chunk:
    return Chunk(
        chunk_id=f"c{i}",
        subject_id="operating_systems",
        source_id=source,
        pages=pages or [i],
        heading_path=["Processes"],
        element_ids=[f"e{i}"],
        text=" ".join(["word"] * words),
        token_count=words,
        chunking_config_version="t",
    )


def _hits(*chunks):
    return [ScoredChunk(c, 1.0 - n / 10, n + 1) for n, c in enumerate(chunks)]


class FakeRetriever:
    def __init__(self, chunks):
        self.chunks = chunks
        self.calls = []

    def search(self, query, k, subject_id=None):
        self.calls.append((query, k, subject_id))
        return _hits(*self.chunks)[:k]


class FakeGenerator:
    def __init__(self, reply):
        self.reply = reply
        self.messages = None

    def generate(self, messages):
        self.messages = messages
        reply = self.reply(messages) if callable(self.reply) else self.reply
        return GenerationResult(reply, {"total_seconds": 0.1, "done_reason": "stop"})

    def model_info(self):
        return {"model": "fake"}


# --- context ---------------------------------------------------------------------------


def test_context_keeps_rank_order_and_stops_at_limits():
    hits = _hits(_chunk(1, 40), _chunk(2, 40), _chunk(3, 10), _chunk(4, 40))
    items = assemble_context(hits, max_chunks=3, max_words=100, unit_by_source={})
    # chunk 3 alone would fit after 1+2, chunk 4 would not; the context is a ranking prefix
    assert [e.chunk_id for e in items] == ["c1", "c2", "c3"]
    assert [e.label for e in items] == ["S1", "S2", "S3"]
    items = assemble_context(hits, max_chunks=5, max_words=85)
    assert [e.chunk_id for e in items] == ["c1", "c2"]  # c3 would make 90 words


def test_first_chunk_is_kept_even_if_over_budget():
    items = assemble_context(_hits(_chunk(1, 500)), max_chunks=3, max_words=100)
    assert len(items) == 1


def test_location_uses_unit_and_page_ranges():
    assert location("os_notes_02", [32], "slide") == "os_notes_02 slide 32"
    assert location("tcpip_notes_01", [9, 10, 11]) == "tcpip_notes_01 pages 9-11"
    assert location("x", [3, 7]) == "x pages 3, 7"


# --- citations and abstention ----------------------------------------------------------


def test_parse_citations_groups_order_and_invalid():
    text = "A [S2]. B [S1, S3]; C [s2][S9]. Not a cite: [Figure 1], S4."
    cited, invalid = parse_citations(text, {"S1", "S2", "S3"})
    assert cited == ["S2", "S1", "S3"]
    assert invalid == ["S9"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("INSUFFICIENT EVIDENCE\nThe notes do not cover cables.", True),
        ("**INSUFFICIENT EVIDENCE**: nothing on this.", True),
        ("\n  Insufficient evidence\n...", True),
        ("A process is ... [S1]\n\nINSUFFICIENT EVIDENCE\nPart (b) is not covered.", False),
        ("The notes do not cover cable types.\n\nEvidence coverage: none", True),
        ("A PCB holds state [S1].\n**Evidence coverage:** partial", False),
    ],
)
def test_is_insufficient_first_line_marker_or_coverage_none(text, expected):
    assert is_insufficient(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Answer [S1]\nEvidence coverage: complete", "complete"),
        ("Answer\n**Evidence coverage: Partial.**", "partial"),
        ("Answer\n**Evidence coverage:** partial", "partial"),
        ("Answer\n> Evidence coverage: none", "none"),
        ("Answer\nEvidence coverage: mostly", None),
        ("Answer without a rating", None),
    ],
)
def test_evidence_coverage_reads_last_rating_line(text, expected):
    assert evidence_coverage(text) == expected


def test_strip_reasoning_removes_think_block():
    assert strip_reasoning("<think>hmm\nplan</think>\n\nAnswer [S1]") == "Answer [S1]"


# --- prompt ----------------------------------------------------------------------------


def test_messages_hold_rules_evidence_marks_and_question_last():
    items = assemble_context(_hits(_chunk(1)), 3, 100, {"os_notes_02": "slide"})
    messages = build_messages("answer-0.1", "What is a PCB?", items, marks=4)
    assert messages[0]["role"] == "system" and "INSUFFICIENT EVIDENCE" in messages[0]["content"]
    user = messages[1]["content"]
    assert "[S1] os_notes_02 slide 1" in user
    assert user.rstrip().endswith("What is a PCB?")
    assert "(4 marks)" in user
    with pytest.raises(ValueError, match="unknown prompt"):
        build_messages("answer-9", "q", items)


# --- application -----------------------------------------------------------------------


def test_answerer_end_to_end_with_fakes():
    retriever = FakeRetriever([_chunk(1), _chunk(2)])
    generator = FakeGenerator("<think>x</think>A PCB stores state [S1]. Also [S7].")
    answerer = QuestionAnswerer(retriever, generator, CONFIG, {"os_notes_02": "slide"})
    answer = answerer.answer("What is a PCB?", "operating_systems", 4)
    assert retriever.calls == [("What is a PCB?", 3, "operating_systems")]
    assert answer.text == "A PCB stores state [S1]. Also [S7]."
    assert answer.cited_labels == ["S1"]
    assert answer.invalid_labels == ["S7"]
    assert [e.location for e in answer.cited_evidence] == ["os_notes_02 slide 1"]
    assert answer.insufficient_evidence is False
    assert answer.prompt_version == "answer-0.1" and answer.config_version == "gen-test"


# --- evaluation ------------------------------------------------------------------------


def _record(rid, status="verified", pages=(1,), split="development"):
    return {
        "record_id": rid,
        "subject_id": "operating_systems",
        "question_type": "short_answer",
        "question": {"text": f"Question {rid}?", "parent_context": None, "marks": 2},
        "relevant_locations": [{"source_id": "os_notes_02", "pages": list(pages), "relevance": 2}],
        "reference_answer": {"text": "Ref."},
        "key_points": [{"point": "kp"}],
        "verification": {"status": status},
        "dataset_split": split,
    }


def _dataset(tmp_path, records):
    path = tmp_path / "eval-all-v0.1.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def test_generation_eval_scores_abstention_and_citations(tmp_path):
    def reply(messages):
        q = messages[1]["content"]
        if "R2" in q:
            return "INSUFFICIENT EVIDENCE\nNot covered."
        if "R3" in q:
            return "INSUFFICIENT EVIDENCE\nNot covered."
        return "Answer [S1][S2] [S9]"

    dataset = _dataset(
        tmp_path,
        [
            _record("R1"),
            {**_record("R2", status="insufficient_evidence"), "reference_answer": None},
            _record("R3"),
            _record("R4", split="validation"),
        ],
    )
    answerer = QuestionAnswerer(
        FakeRetriever([_chunk(1), _chunk(2)]), FakeGenerator(reply), CONFIG, {}
    )
    result = run_generation_eval(CONFIG, answerer, dataset)
    s = result["summary"]
    assert s["records"] == 3  # validation record excluded
    assert s["abstention"] == {
        "correct_abstentions": 1,
        "expected_abstentions": 1,
        "false_abstentions": 1,
        "answerable": 2,
    }
    r1 = result["per_record"][0]
    assert r1["metrics"]["citation_validity"] == pytest.approx(2 / 3)
    assert r1["metrics"]["cited_relevant_precision"] == 0.5  # S1 on page 1 relevant, S2 not
    assert r1["metrics"]["context_recall"] == 1.0
    assert s["answers_with_invalid_citation"] == 1

    path = write_report(result, tmp_path / "reports")
    assert "ABSTENTION MISMATCH" in path.read_text(encoding="utf-8")
    assert path.with_name(path.stem + ".rubric.csv").is_file()
    assert path.with_suffix(".json").is_file()


def test_generation_eval_refuses_test_split(tmp_path):
    dataset = _dataset(tmp_path, [_record("R1", split="test")])
    answerer = QuestionAnswerer(FakeRetriever([]), FakeGenerator("x"), CONFIG, {})
    with pytest.raises(HeldOutSplitError):
        run_generation_eval(CONFIG, answerer, dataset, split="test")


def test_generation_eval_refuses_holdout_split(tmp_path):
    dataset = _dataset(tmp_path, [_record("R1", split="holdout")])
    answerer = QuestionAnswerer(FakeRetriever([]), FakeGenerator("x"), CONFIG, {})
    with pytest.raises(HeldOutSplitError, match="holdout"):
        run_generation_eval(CONFIG, answerer, dataset, split="holdout")


# --- Ollama client (no server) ---------------------------------------------------------


class _Stream(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_ollama_chat_joins_stream_and_reports_stats(monkeypatch):
    lines = [
        {"message": {"content": "Hello "}, "done": False},
        {"message": {"content": "[S1]"}, "done": False},
        {
            "message": {"content": ""},
            "done": True,
            "eval_count": 20,
            "eval_duration": 500_000_000,
            "prompt_eval_count": 300,
            "done_reason": "stop",
        },
    ]
    sent = {}

    def fake_open(self, path, payload=None):
        sent.update(payload or {})
        return _Stream("".join(json.dumps(x) + "\n" for x in lines).encode())

    monkeypatch.setattr(OllamaChat, "_open", fake_open)
    result = OllamaChat("qwen3:8b", options={"temperature": 0}).generate([{"role": "user"}])
    assert result.text == "Hello [S1]"
    assert result.stats["tokens_per_second"] == 40.0
    assert result.stats["prompt_tokens"] == 300
    assert sent["think"] is False and sent["stream"] is True
    assert sent["options"] == {"temperature": 0}


def test_search_query_can_differ_from_question_shown_to_model():
    retriever = FakeRetriever([_chunk(1)])
    generator = FakeGenerator("Answer [S1]")
    answerer = QuestionAnswerer(retriever, generator, CONFIG, {})
    answerer.answer("Earlier parts...\nNow part (ii)?", None, None, retrieval_query="part (ii)?")
    assert retriever.calls[0][0] == "part (ii)?"
    assert generator.messages[1]["content"].rstrip().endswith("Earlier parts...\nNow part (ii)?")


def test_generation_eval_shows_earlier_parts_to_model_only(tmp_path):
    def rec(rid, sub, text):
        r = _record(rid)
        r["exam"] = {"paper_id": "P"}
        r["question"].update(parent_number="Q1", subquestion_number=sub, parent_context="Stem.")
        r["question"]["text"] = text
        return r

    dataset = _dataset(tmp_path, [rec("R1", "b(i)", "Created."), rec("R2", "b(ii)", "Waits.")])
    retriever = FakeRetriever([_chunk(1)])
    generator = FakeGenerator("Answer [S1]")
    answerer = QuestionAnswerer(retriever, generator, CONFIG, {})
    cfg = {**CONFIG, "question": {"include_previous_parts": True}}
    info = {"retrieval_config": {"query": {"include_parent_context": True}}}
    result = run_generation_eval(cfg, answerer, dataset, info=info)
    r2 = result["per_record"][1]
    assert r2["retrieval_query"] == "Stem.\nWaits."
    assert "(b(i)) Created." in r2["question"]
    assert retriever.calls[1][0] == "Stem.\nWaits."


def test_selected_records_keep_their_earlier_parts(tmp_path):
    # Running only some records must not change their questions: earlier parts come from the
    # whole dataset file, not from the selection (calculation-improvement-design.md, E1).
    def rec(rid, sub, text):
        r = _record(rid)
        r["exam"] = {"paper_id": "P"}
        r["question"].update(parent_number="Q1", subquestion_number=sub, parent_context="Stem.")
        r["question"]["text"] = text
        return r

    dataset = _dataset(tmp_path, [rec("R1", "b(i)", "Created."), rec("R2", "b(ii)", "Waits.")])
    answerer = QuestionAnswerer(FakeRetriever([_chunk(1)]), FakeGenerator("A [S1]"), CONFIG, {})
    cfg = {**CONFIG, "question": {"include_previous_parts": True}}
    info = {"retrieval_config": {"query": {"include_parent_context": True}}}
    result = run_generation_eval(cfg, answerer, dataset, info=info, record_ids={"R2"})
    assert [r["record_id"] for r in result["per_record"]] == ["R2"]
    assert "(b(i)) Created." in result["per_record"][0]["question"]
    assert result["record_filter"] == ["R2"]
    with pytest.raises(ValueError, match="R9"):
        run_generation_eval(cfg, answerer, dataset, info=info, record_ids={"R2", "R9"})


def test_oracle_context_puts_labelled_pages_first(tmp_path):
    from ai_answerme.evaluation.oracle import OracleRetriever

    chunks = [_chunk(1), _chunk(2), _chunk(3), _chunk(4)]
    base = FakeRetriever(chunks)  # ranks c1, c2, c3, c4
    oracle = OracleRetriever(base, chunks)
    oracle.labels = {("os_notes_02", 4): 2, ("os_notes_02", 3): 1}
    assert [h.chunk.chunk_id for h in oracle.search("q", 3)] == ["c4", "c3", "c1"]
    assert [h.rank for h in oracle.search("q", 3)] == [1, 2, 3]

    generator = FakeGenerator("Answer [S1]")
    answerer = QuestionAnswerer(oracle, generator, CONFIG, {})
    dataset = _dataset(tmp_path, [_record("R1", pages=(2,))])
    result = run_generation_eval(CONFIG, answerer, dataset)
    assert result["oracle_context"] is True
    assert result["per_record"][0]["evidence"][0]["location"].endswith("page 2")
    assert result["per_record"][0]["metrics"]["context_recall"] == 1.0
    path = write_report(result, tmp_path / "reports")
    assert path.name.endswith("-oracle.md") and "Oracle context" in path.read_text("utf-8")


def test_query_expansion_is_used_for_search_only():
    from ai_answerme.generation.query_expansion import expand_query

    retriever = FakeRetriever([_chunk(1)])
    expander = FakeGenerator("<think>x</think>**Ready/Suspend** and Blocked/Suspend states.")
    generator = FakeGenerator("Answer [S1]")
    cfg = {**CONFIG, "query_expansion": {"prompt_version": "expand-0.1"}}
    answerer = QuestionAnswerer(retriever, generator, cfg, {}, expander=expander)
    answer = answerer.answer("Draw the 7-State model.", "operating_systems", 5)

    passage = "Ready/Suspend and Blocked/Suspend states."
    assert retriever.calls[0][0] == "Draw the 7-State model.\n" + passage
    assert answer.query_expansion == passage and answer.search_query == retriever.calls[0][0]
    assert "Ready/Suspend" not in generator.messages[1]["content"]  # never shown as evidence
    assert expander.messages[1]["content"].endswith("Draw the 7-State model.")
    assert "expansion_seconds" in answer.timing
    with pytest.raises(ValueError, match="unknown query expansion"):
        expand_query(expander, "expand-9", "q")


def test_no_expansion_by_default():
    retriever = FakeRetriever([_chunk(1)])
    answer = QuestionAnswerer(retriever, FakeGenerator("A [S1]"), CONFIG, {}).answer("q")
    assert answer.query_expansion is None and retriever.calls[0][0] == "q"
