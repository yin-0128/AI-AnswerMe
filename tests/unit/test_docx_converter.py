import io
import json

import docx
import pytest

from ai_answerme.evaluation.docx_converter import parse_pages, question_ids
from ai_answerme.evaluation.docx_reader import DocxInputError

from .conftest import PAPER, add_equation, build_doc, good_question, make_floating, png_bytes


def _messages(result, severity):
    return [i.message for i in result.issues if i.severity == severity]


# ---------------------------------------------------------------- happy path


def test_converts_valid_document_and_writes_outputs(tmp_path, converter, project):
    q = good_question()
    q["question_images"] = [(png_bytes(), "Figure 1: process states")]
    q2 = good_question("QUESTION Q1(b)", "Describe round-robin scheduling with an example.")
    doc = build_doc(tmp_path / "paper.docx", PAPER, [q, q2])

    result = converter.convert(doc)

    assert result.errors == []
    assert result.written
    assert [r.record_id for r in result.records] == [
        "UCCD2103_MAY2024-Q1A",
        "UCCD2103_MAY2024-Q1B",
    ]
    rec = result.records[0]
    assert rec.subject_id == "operating_systems"
    assert rec.dataset_split == "development"  # taken from config, not the document
    assert rec.question.parent_number == "Q1" and rec.question.subquestion_number == "a"
    assert rec.question.marks == 5 and rec.question.original_page == 2
    assert rec.exam.year == 2024 and rec.exam.course_code == "UCCD2103"
    assert rec.relevant_locations[0].source_id == "operating_systems:os_notes_04"
    assert rec.relevant_locations[0].pages == [12, 13]
    assert [k.marks for k in rec.key_points] == [2, 3]
    assert rec.key_points[0].point == "Process has own address space"
    assert rec.evidence[0].filename == "os_notes_04.pptx"
    assert rec.evidence[0].supporting_points == [k.point for k in rec.key_points]
    assert rec.reference_answer.text.startswith("A process is")
    assert rec.visual_assets == ["UCCD2103_MAY2024-Q1A-QIMG-01"]

    lines = (
        (project.records_dir / "UCCD2103_MAY2024.jsonl").read_text(encoding="utf-8").splitlines()
    )
    assert len(lines) == 2 and json.loads(lines[0])["schema_version"] == "eval-record/0.1"
    manifest = json.loads(
        (project.records_dir / "UCCD2103_MAY2024.assets.jsonl").read_text(encoding="utf-8")
    )
    assert manifest["role"] == "question_image"
    assert manifest["caption"] == "Figure 1: process states"
    assert manifest["path"] == "data/assets/question_images/UCCD2103_MAY2024-Q1A-QIMG-01.png"
    assert (project.project_root / manifest["path"]).read_bytes() == png_bytes()
    assert "WRITTEN" in result.report_path.read_text(encoding="utf-8")


def test_blank_marks_is_null_and_zero_is_zero(tmp_path, converter):
    q1, q2 = good_question(), good_question("QUESTION Q2", "State one function of an OS kernel.")
    q1["metadata"]["marks"] = ""
    q2["metadata"]["marks"] = "0"
    result = converter.convert(build_doc(tmp_path / "p.docx", PAPER, [q1, q2]), write=False)
    assert [r.question.marks for r in result.records] == [None, 0]
    assert result.records[1].question.subquestion_number is None


def test_step_a_record_without_answer_is_valid_draft(tmp_path, converter):
    q = good_question()
    q["answer"], q["key_points"], q["evidence"] = [], [], []
    result = converter.convert(build_doc(tmp_path / "p.docx", PAPER, [q]), write=False)
    assert result.errors == []
    assert result.records[0].reference_answer is None
    assert "REFERENCE ANSWER is empty" in _messages(result, "warning")


# ---------------------------------------------------------------- errors


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda q: q.update(question_text=""), "QUESTION TEXT is empty"),
        (lambda q: q["verification"].update(status="approved"), "verification status 'approved'"),
        (lambda q: q["metadata"].update(marks="five"), "marks 'five' is not a whole number"),
        (lambda q: q["metadata"].update(question_type="poem"), "question_type 'poem'"),
        (lambda q: q.update(relevant=[["os_notes_99", "3", "2"]]), "does not resolve"),
        (lambda q: q.update(relevant=[["os_notes_04", "3-1", "2"]]), "invalid page range"),
        (lambda q: q.update(relevant=[["os_notes_04", "3", "5"]]), "relevance must be 1 or 2"),
        (lambda q: q.update(evidence=[["os_notes_04", "12", "", "7"]]), "key point '7' does not"),
        (lambda q: q["verification"].update(date="06/12/2026"), "is not YYYY-MM-DD"),
    ],
)
def test_field_errors_block_output(tmp_path, converter, project, mutate, expected):
    q = good_question()
    mutate(q)
    result = converter.convert(build_doc(tmp_path / "p.docx", PAPER, [q]))
    assert any(expected in m for m in _messages(result, "error")), _messages(result, "error")
    assert not result.written
    assert not (project.records_dir / "UCCD2103_MAY2024.jsonl").exists()
    assert "NOT WRITTEN" in result.report_path.read_text(encoding="utf-8")


def test_verified_requires_answer_reviewer_and_date(tmp_path, converter):
    q = good_question()
    q["verification"] = {"status": "verified", "reviewer": "", "date": ""}
    result = converter.convert(build_doc(tmp_path / "p.docx", PAPER, [q]), write=False)
    assert any("requires a reviewer" in m for m in _messages(result, "error"))

    q = good_question()
    q["answer"] = []
    q["verification"] = {"status": "verified", "reviewer": "Yin", "date": "2026-12-06"}
    result = converter.convert(build_doc(tmp_path / "p2.docx", PAPER, [q]), write=False)
    assert any("requires a non-empty reference answer" in m for m in _messages(result, "error"))


def test_duplicate_record_ids(tmp_path, converter):
    doc = build_doc(tmp_path / "p.docx", PAPER, [good_question(), good_question()])
    result = converter.convert(doc, write=False)
    assert "Duplicate record_id" in _messages(result, "error")


def test_unknown_paper_and_subject_mismatch(tmp_path, converter):
    result = converter.convert(
        build_doc(
            tmp_path / "p.docx", {**PAPER, "paper_id": "XXXX0000_MAY2000"}, [good_question()]
        ),
        write=False,
    )
    assert any("not in configs/evaluation_dataset.json" in m for m in _messages(result, "error"))

    result = converter.convert(
        build_doc(tmp_path / "p2.docx", {**PAPER, "subject_id": "oosad"}, [good_question()]),
        write=False,
    )
    assert any("subject_id 'oosad'" in m for m in _messages(result, "error"))


def test_missing_paper_metadata_and_original_pdf(tmp_path, converter):
    result = converter.convert(build_doc(tmp_path / "p.docx", None, [good_question()]), write=False)
    assert "Missing 'PAPER METADATA' section" in _messages(result, "error")

    paper = {**PAPER, "original_pdf": "nope.pdf"}
    result = converter.convert(
        build_doc(tmp_path / "p2.docx", paper, [good_question()]), write=False
    )
    assert any("original_pdf does not resolve" in m for m in _messages(result, "error"))


def test_invalid_question_heading(tmp_path, converter):
    doc = build_doc(tmp_path / "p.docx", PAPER, [good_question("QUESTION 1a")])
    result = converter.convert(doc, write=False)
    assert any("invalid question heading" in m for m in _messages(result, "error"))


# ---------------------------------------------------------------- warnings / unsupported


def test_unsupported_content_is_reported_not_dropped(tmp_path, converter):
    q = good_question()
    q["answer_images"] = [(png_bytes(), "diagram")]

    def hook(document):
        add_equation(document.add_paragraph("Equation follows"))
        floating = document.add_paragraph()
        floating.add_run().add_picture(io.BytesIO(png_bytes()))
        make_floating(floating)

    result = converter.convert(build_doc(tmp_path / "p.docx", PAPER, [q], hook), write=False)
    warnings = " | ".join(_messages(result, "warning"))
    assert "Word equation" in warnings
    assert "floating image" in warnings
    assert result.records[0].visual_assets == ["UCCD2103_MAY2024-Q1A-AIMG-01"]


def test_image_outside_assets_section_is_flagged(tmp_path, converter):
    q = good_question()
    doc_path = build_doc(tmp_path / "p.docx", PAPER, [q])
    d = docx.Document(str(doc_path))
    for i, p in enumerate(d.paragraphs):
        if p.text == "REFERENCE ANSWER":
            d.paragraphs[i + 1].add_run().add_picture(io.BytesIO(png_bytes()))
            break
    d.save(str(doc_path))
    result = converter.convert(doc_path, write=False)
    assert any("cannot be associated" in m for m in _messages(result, "warning"))


def test_near_duplicates_within_and_across_papers(tmp_path, converter, project):
    text = "Explain the difference between a process and a thread."
    q1 = good_question("QUESTION Q1(a)", text)
    q2 = good_question("QUESTION Q2(a)", text + " ")
    result = converter.convert(build_doc(tmp_path / "a.docx", PAPER, [q1, q2]))
    assert any("Near-duplicate of UCCD2103_MAY2024-Q2A" in m for m in _messages(result, "warning"))

    paper2 = {**PAPER, "paper_id": "UCCD2103_MAY2025", "original_pdf": ""}
    result2 = converter.convert(build_doc(tmp_path / "b.docx", paper2, [good_question()]))
    assert any("ACTION REQUIRED" in m for m in _messages(result2, "warning"))


def test_empty_parent_context_warns(tmp_path, converter):
    q = good_question()
    q["parent_context"] = ""
    result = converter.convert(build_doc(tmp_path / "p.docx", PAPER, [q]), write=False)
    assert any("PARENT CONTEXT is empty" in m for m in _messages(result, "warning"))
    q["parent_context"] = "none"
    result = converter.convert(build_doc(tmp_path / "p2.docx", PAPER, [q]), write=False)
    assert result.records[0].question.parent_context is None


# ---------------------------------------------------------------- input safety and helpers


def test_rejects_non_docx_inputs(tmp_path, converter):
    fake = tmp_path / "fake.docx"
    fake.write_bytes(b"not a zip")
    with pytest.raises(DocxInputError):
        converter.convert(fake)
    macro = tmp_path / "paper.docm"
    macro.write_bytes(b"PK")
    with pytest.raises(DocxInputError):
        converter.convert(macro)


def test_question_ids_and_pages():
    assert question_ids("QUESTION Q1(a)") == ("Q1", "a", "Q1A")
    assert question_ids("QUESTION Q3(b)(ii)") == ("Q3", "b(ii)", "Q3B-II")
    assert question_ids("QUESTION Q4") == ("Q4", None, "Q4")
    assert parse_pages("12, 14-16") == [12, 14, 15, 16]
    with pytest.raises(ValueError):
        parse_pages("abc")
