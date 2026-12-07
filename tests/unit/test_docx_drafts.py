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


NEW_QUESTION = {
    "question": {
        "marks": "4",
        "question_type": "explanation",
        "original_page": "3",
        "parent_context": "none",
        "text": "Explain what a thread is.",
        "figure_text": "",
    },
    "relevant_locations": [["os_notes_04", "13", "2"], ["os_notes_04", "12", "1"]],
    **DRAFT,
}


def test_new_question_block_is_added_to_the_copy(tmp_path, converter):
    src = build_doc(tmp_path / "paper.docx", PAPER, [_empty_question()])
    before = src.read_bytes()
    out = tmp_path / "drafts/paper.draft.docx"
    report = fill_drafts(src, out, {"QUESTION Q2(a)": NEW_QUESTION})
    assert src.read_bytes() == before
    assert report.added == ["QUESTION Q2(a)"]
    assert "QUESTION TEXT" in report.filled["QUESTION Q2(a)"]
    assert "RELEVANT LOCATIONS" in report.filled["QUESTION Q2(a)"]

    result = converter.convert(out, write=False)
    assert not result.errors, result.errors
    by_id = {r.record_id: r.model_dump(mode="json") for r in result.records}
    new = next(r for rid, r in by_id.items() if rid.endswith("Q2A"))
    assert new["question"]["text"] == "Explain what a thread is."
    assert new["question"]["marks"] == 4 and new["question"]["original_page"] == 3
    assert new["question_type"] == "explanation"
    assert new["verification"]["status"] == "draft"
    assert {
        (loc["source_id"].split(":")[-1], tuple(loc["pages"]), loc["relevance"])
        for loc in new["relevant_locations"]
    } == {
        ("os_notes_04", (13,), 2),
        ("os_notes_04", (12,), 1),
    }


def test_question_part_for_existing_question_fills_only_empty_fields(tmp_path):
    src = build_doc(tmp_path / "paper.docx", PAPER, [_empty_question()])
    report = fill_drafts(src, tmp_path / "o.docx", {"QUESTION Q1(a)": NEW_QUESTION})
    assert report.added == []
    assert "QUESTION TEXT" in report.skipped["QUESTION Q1(a)"]  # owner's text kept


def test_answer_images_go_into_empty_answer_assets_with_caption(tmp_path, converter):
    from .conftest import png_bytes

    image = tmp_path / "diagram.png"
    image.write_bytes(png_bytes())
    src = build_doc(tmp_path / "paper.docx", PAPER, [_empty_question()])
    out = tmp_path / "drafts/paper.draft.docx"
    draft = dict(DRAFT, answer_images=[{"path": str(image), "caption": "Use case diagram"}])
    report = fill_drafts(src, out, {"QUESTION Q1(a)": draft})
    assert "ANSWER ASSETS" in report.filled["QUESTION Q1(a)"]

    result = converter.convert(out, write=False)
    assert not result.errors, result.errors
    assets = [a.asset for a in result.assets if a.asset.role == "answer_image"]
    assert len(assets) == 1 and assets[0].caption == "Use case diagram"

    # a second pass over the filled copy keeps the existing image and reports a skip
    again = fill_drafts(out, tmp_path / "drafts/again.docx", {"QUESTION Q1(a)": draft})
    assert "ANSWER ASSETS" in again.skipped["QUESTION Q1(a)"]
