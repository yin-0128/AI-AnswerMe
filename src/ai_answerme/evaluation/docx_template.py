"""Generate the controlled Word authoring template (docs/data/docx-authoring-template.md)."""

from __future__ import annotations

import re
from pathlib import Path

import docx
from docx.shared import Pt

from ai_answerme.domain.evaluation import QUESTION_TYPES, VERIFICATION_STATUSES
from ai_answerme.evaluation.docx_converter import PAPER_LABEL, question_ids
from ai_answerme.evaluation.docx_numbering import restart_key_point_numbering

PAPER_ID_RE = re.compile(r"^(?P<code>[A-Z]{4}\d{4})_(?P<month>[A-Z]+)(?P<year>\d{4})$")

INSTRUCTIONS = [
    "INSTRUCTIONS — text above 'PAPER METADATA' is ignored by the converter.",
    "Do not rename the upper-case headings. Leave unknown values empty; never guess marks.",
    "One 'QUESTION Qn(x)' block per independently answerable subquestion. "
    "Copy a whole block to add more; renumber its heading "
    "(e.g. QUESTION Q2(b), QUESTION Q3(a)(i)).",
    "PARENT CONTEXT: shared stem text of the parent question, or the word 'none'.",
    "Images: paste as 'In line with text' PNG/JPG in the ASSETS sections only, "
    "with one caption paragraph directly under each image.",
    "RELEVANT LOCATIONS / EVIDENCE: source = lecture file name without extension "
    "(e.g. os_notes_04); pages like '12' or '12-14' or '12, 15'. relevance: 2 = answers it, "
    "1 = partial/supporting. supports_points = KEY POINTS numbers (e.g. '1, 3').",
    f"question_type: {', '.join(QUESTION_TYPES)}.",
    f"status: {', '.join(VERIFICATION_STATUSES)}. Only a human reviewer sets 'verified' "
    "(requires answer, reviewer and date YYYY-MM-DD).",
    "Figures: the optional section QUESTION FIGURE TEXT is for typing what a figure or "
    "table in the question shows (values, labels, connections) when the question depends "
    "on it. The answer model cannot see images.",
    "Step A (retrieval labels) needs only QUESTION TEXT + RELEVANT LOCATIONS; "
    "the answer can be added later (Step B).",
]


def _table_style(document):
    """'Table Grid' if the document defines it (documents saved by Word may not)."""
    try:
        return document.styles["Table Grid"]
    except KeyError:
        return document.tables[0].style if document.tables else None


def _field_table(document, rows: list[tuple[str, str]]) -> None:
    table = document.add_table(rows=1, cols=2)
    table.style = _table_style(document)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Field", "Value"
    for key, value in rows:
        cells = table.add_row().cells
        cells[0].text, cells[1].text = key, value


def _grid_table(document, header: list[str], empty_rows: int = 2) -> None:
    table = document.add_table(rows=1 + empty_rows, cols=len(header))
    table.style = _table_style(document)
    for cell, text in zip(table.rows[0].cells, header, strict=True):
        cell.text = text


def paper_metadata(paper_id: str | None, config: dict) -> list[tuple[str, str]]:
    values = dict.fromkeys(
        ["subject_id", "course_code", "course_title", "year", "session", "paper_id"], ""
    )
    values.update(original_pdf="", exam_date="")
    if paper_id:
        paper_cfg = config["papers"].get(paper_id)
        if paper_cfg is None:
            raise ValueError(f"paper_id '{paper_id}' is not in configs/evaluation_dataset.json")
        subject = config["subjects"][paper_cfg["subject_id"]]
        values.update(
            subject_id=paper_cfg["subject_id"],
            course_code=subject["course_code"],
            course_title=subject["title"],
            paper_id=paper_id,
            original_pdf=f"{paper_id}.pdf",
        )
        m = PAPER_ID_RE.match(paper_id)
        if m:  # derived from the paper's own file name, not guessed
            values.update(year=m["year"], session=m["month"])
    return list(values.items())


def add_question_block(document, question: str) -> None:
    """Append an empty 'QUESTION <question>' block (status draft) at the end of the body."""
    question_ids(f"QUESTION {question}")  # validate numbering
    document.add_heading(f"QUESTION {question}", level=1)
    document.add_heading("QUESTION METADATA", level=2)
    _field_table(document, [("marks", ""), ("question_type", ""), ("original_page", "")])
    for label in ("PARENT CONTEXT", "QUESTION TEXT", "QUESTION ASSETS", "QUESTION FIGURE TEXT"):
        document.add_heading(label, level=2)
        document.add_paragraph("")
    document.add_heading("RELEVANT LOCATIONS", level=2)
    _grid_table(document, ["source_id", "pages", "relevance"])
    document.add_heading("REFERENCE ANSWER", level=2)
    document.add_paragraph("")
    document.add_heading("KEY POINTS", level=2)
    document.add_paragraph("", style="List Number")
    document.add_heading("EVIDENCE REFERENCES", level=2)
    _grid_table(document, ["source_id", "page_or_slide", "section", "supports_points"])
    document.add_heading("ANSWER ASSETS", level=2)
    document.add_paragraph("")
    document.add_heading("VERIFICATION", level=2)
    _field_table(document, [("status", "draft"), ("reviewer", ""), ("date", ""), ("notes", "")])


def build_template(path: Path, config: dict, paper_id: str | None, questions: list[str]) -> Path:
    for q in questions:
        question_ids(f"QUESTION {q}")  # validate numbering early

    document = docx.Document()
    document.styles["Normal"].font.size = Pt(11)
    for line in INSTRUCTIONS:
        document.add_paragraph(line).runs[0].italic = True

    document.add_heading(PAPER_LABEL, level=1)
    _field_table(document, paper_metadata(paper_id, config))

    for q in questions:
        add_question_block(document, q)

    restart_key_point_numbering(document)
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(path))
    return path
