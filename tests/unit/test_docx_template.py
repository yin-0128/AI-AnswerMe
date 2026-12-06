import pytest

from ai_answerme.evaluation.docx_template import build_template

from .conftest import CONFIG


def test_generated_template_round_trips_through_converter(tmp_path, converter):
    path = build_template(tmp_path / "t.docx", CONFIG, "UCCD2103_MAY2024", ["Q1(a)", "Q1(b)"])
    result = converter.convert(path, write=False)

    assert result.paper_id == "UCCD2103_MAY2024"
    assert [r.record_id for r in result.records] == [
        "UCCD2103_MAY2024-Q1A",
        "UCCD2103_MAY2024-Q1B",
    ]
    rec = result.records[0]
    assert rec.exam.year == 2024 and rec.exam.session == "MAY"
    assert rec.exam.course_code == "UCCD2103" and rec.exam.original_pdf == "UCCD2103_MAY2024.pdf"
    assert rec.verification.status == "draft"
    # An unfilled template must fail only because the questions are not written yet.
    assert {i.message for i in result.errors} == {"QUESTION TEXT is empty"}
    assert not any("is missing" in i.message for i in result.issues)


def test_rejects_unknown_paper_and_bad_numbering(tmp_path):
    with pytest.raises(ValueError):
        build_template(tmp_path / "t.docx", CONFIG, "NOPE_MAY2024", ["Q1(a)"])
    with pytest.raises(ValueError):
        build_template(tmp_path / "t2.docx", CONFIG, None, ["1a"])
