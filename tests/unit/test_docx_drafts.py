import pytest

from ai_answerme.evaluation.docx_drafts import DraftError, fill_drafts

from .conftest import PAPER, build_doc, good_question


def _empty_question(heading="QUESTION Q1(a)"):
    q = good_question(heading)
    q["answer"], q["key_points"] = [], []
    q["evidence"] = [["", "", "", ""], ["", "", "", ""]]
    q["verification"] = {"status": "draft", "reviewer": "", "date": "", "notes": ""}
    return q


DRAFT = {
    "answer": [
        {"p": "A process is a program in execution."},
        {"list": "Threads share the address space."},
        {"table": [["Item", "Value"], ["P1", "5"]]},
    ],
    "key_points": ["Process definition (2 marks)", "Threads share resources (3 marks)"],
    "evidence": [
        ["os_notes_04", "12", "Processes", "1"],
        ["os_notes_04", "13", "Threads", "2"],
        ["os_notes_04", "12-13", "Processes", "1, 2"],
    ],
    "notes": "Draft by Claude from cited notes; needs review.",
}


def test_fill_drafts_produces_valid_records(tmp_path, converter):
    src = build_doc(tmp_path / "paper.docx", PAPER, [_empty_question()])
    before = src.read_bytes()
    out = tmp_path / "drafts/paper.draft.docx"
    report = fill_drafts(src, out, {"QUESTION Q1(a)": DRAFT})
    assert src.read_bytes() == before  # the original is never modified
    assert report.filled["QUESTION Q1(a)"] == [
        "REFERENCE ANSWER",
        "KEY POINTS",
        "EVIDENCE REFERENCES",
        "VERIFICATION notes",
    ]

    result = converter.convert(out, write=False)
    assert not result.errors, result.errors
    record = result.records[0].model_dump(mode="json")
    blocks = record["reference_answer"]["content_blocks"]
    assert [b["type"] for b in blocks] == ["paragraph", "list_item", "table"]
    assert blocks[2]["rows"] == [["Item", "Value"], ["P1", "5"]]
    assert [k["marks"] for k in record["key_points"]] == [2, 3]
    assert len(record["evidence"]) == 3  # two blank rows filled, one row added
    assert record["evidence"][2]["supporting_points"] == [
        "Process definition",
        "Threads share resources",
    ]
    assert record["verification"]["status"] == "draft"  # status is never changed
    assert record["verification"]["notes"].startswith("Draft by Claude")


def test_human_content_is_never_overwritten(tmp_path):
    q = _empty_question()
    q["answer"] = ["Owner's own answer."]
    src = build_doc(tmp_path / "paper.docx", PAPER, [q])
    report = fill_drafts(src, tmp_path / "out.docx", {"QUESTION Q1(a)": DRAFT})
    assert "REFERENCE ANSWER" in report.skipped["QUESTION Q1(a)"]
    assert "KEY POINTS" in report.filled["QUESTION Q1(a)"]


def test_refuses_original_existing_output_and_unknown_questions(tmp_path):
    src = build_doc(tmp_path / "paper.docx", PAPER, [_empty_question()])
    with pytest.raises(DraftError, match="original"):
        fill_drafts(src, src, {"QUESTION Q1(a)": DRAFT})
    out = tmp_path / "out.docx"
    out.write_bytes(b"x")
    with pytest.raises(DraftError, match="exists"):
        fill_drafts(src, out, {"QUESTION Q1(a)": DRAFT})
    with pytest.raises(DraftError, match="not in the document"):
        fill_drafts(src, tmp_path / "o2.docx", {"QUESTION Q9(z)": DRAFT})


def test_reports_questions_without_drafts(tmp_path):
    src = build_doc(
        tmp_path / "paper.docx", PAPER, [_empty_question(), _empty_question("QUESTION Q1(b)")]
    )
    report = fill_drafts(src, tmp_path / "out.docx", {"QUESTION Q1(a)": DRAFT})
    assert report.questions_without_draft == ["QUESTION Q1(b)"]
