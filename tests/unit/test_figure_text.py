from ai_answerme.evaluation.retrieval_eval import build_query, previous_parts

from .conftest import PAPER, build_doc, good_question, png_bytes


def test_figure_text_is_read_and_optional(tmp_path, converter):
    with_text = good_question()
    with_text["figure_text"] = "Area 1: 50 hosts; Area 2: 27 hosts."
    without = good_question("QUESTION Q1(b)", text="Name the two states of a process.")
    src = build_doc(tmp_path / "p.docx", PAPER, [with_text, without])
    result = converter.convert(src, write=False)
    assert not result.errors, result.errors
    a, b = (r.model_dump(mode="json") for r in result.records)
    assert a["question"]["figure_text"] == "Area 1: 50 hosts; Area 2: 27 hosts."
    assert b["question"]["figure_text"] is None
    # an absent optional section is not reported as missing
    assert not any("QUESTION FIGURE TEXT" in i.message for i in result.issues)


def test_question_images_without_figure_text_warn(tmp_path, converter):
    q = good_question()
    q["question_images"] = [(png_bytes(), "Figure 1")]
    result = converter.convert(build_doc(tmp_path / "p.docx", PAPER, [q]), write=False)
    assert any("QUESTION FIGURE TEXT is empty" in w.message for w in result.warnings)


def test_query_includes_figure_text_between_context_and_question():
    record = {
        "question": {
            "parent_context": "Using VLSM, subnet 155.1.152.0/21.",
            "figure_text": "Area 1: 50 hosts.",
            "text": "First subnet?",
        }
    }
    assert build_query(record, True) == (
        "Using VLSM, subnet 155.1.152.0/21.\nFigure (as described): Area 1: 50 hosts.\n"
        "First subnet?"
    )
    record["question"]["figure_text"] = None
    assert build_query(record, False) == "First subnet?"


def _rec(rid, sub, text, ctx="Stem.", paper="P1"):
    return {
        "record_id": rid,
        "exam": {"paper_id": paper},
        "question": {
            "parent_number": "Q1",
            "subquestion_number": sub,
            "parent_context": ctx,
            "text": text,
        },
    }


def test_previous_parts_follow_shared_stem_in_paper_order():
    records = [
        _rec("A", "a", "Unrelated a.", ctx=None),
        _rec("B", "b", "Unrelated b.", ctx=None),
        _rec("C1", "c(i)", "Process A is created."),
        _rec("C2", "c(ii)", "Process A then waits."),
        _rec("C3", "c(iii)", "Process A is suspended."),
        _rec("X", "c(i)", "Other paper.", paper="P2"),
    ]
    prev = previous_parts(records)
    assert prev["A"] == [] and prev["B"] == []  # no shared stem: independent
    assert prev["C1"] == []
    assert prev["C3"] == ["(c(i)) Process A is created.", "(c(ii)) Process A then waits."]
    assert prev["X"] == []
    query = build_query(records[3], True, prev["C2"])
    assert query == "Stem.\nEarlier parts of this question:\n(c(i)) Process A is created.\n" + (
        "Process A then waits."
    )
