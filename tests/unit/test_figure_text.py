from ai_answerme.evaluation.retrieval_eval import build_query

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
