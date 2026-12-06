from docx import Document
from docx.oxml.ns import qn

from ai_answerme.evaluation.docx_numbering import restart_key_point_numbering
from ai_answerme.evaluation.docx_template import build_template

from .conftest import PAPER, build_doc, good_question
from .test_docx_template import CONFIG


def _key_point_lists(document):
    """[(numId, start value)] for the first key point of each question, in order."""
    numbering = document.part.numbering_part.element
    starts = {}
    for num in numbering.findall(qn("w:num")):
        override = num.find(f"{qn('w:lvlOverride')}/{qn('w:startOverride')}")
        starts[num.get(qn("w:numId"))] = override.get(qn("w:val")) if override is not None else None
    out, in_kp = [], False
    for p in document.paragraphs:
        if p.style.name.startswith("Heading"):
            in_kp = p.text.strip() == "KEY POINTS"
            first = True
            continue
        if in_kp and first:
            num_pr = p._p.pPr.numPr if p._p.pPr is not None else None
            num_id = str(num_pr.numId.val) if num_pr is not None else None
            out.append((num_id, starts.get(num_id)))
            first = False
    return out


def test_each_question_restarts_key_points_at_one(tmp_path, converter):
    questions = [good_question(), good_question("QUESTION Q1(b)", text="Second question?")]
    src = build_doc(tmp_path / "paper.docx", PAPER, questions)
    before = [r.model_dump(mode="json") for r in converter.convert(src, write=False).records]

    document = Document(str(src))
    assert restart_key_point_numbering(document) == 2
    assert restart_key_point_numbering(document) == 0  # a second run changes nothing
    document.save(str(src))

    lists = _key_point_lists(Document(str(src)))
    assert len(lists) == 2
    assert lists[0][0] != lists[1][0]  # separate lists, so Word restarts the count
    assert all(start == "1" for _, start in lists)
    # numbering is display only: the converted records are unchanged
    after = [r.model_dump(mode="json") for r in converter.convert(src, write=False).records]
    assert after == before


def test_template_restarts_key_points_per_question(tmp_path):
    path = build_template(tmp_path / "t.docx", CONFIG, "UCCD2103_MAY2024", ["Q1(a)", "Q1(b)"])
    lists = _key_point_lists(Document(str(path)))
    assert len({num_id for num_id, _ in lists}) == 2
    assert all(start == "1" for _, start in lists)
