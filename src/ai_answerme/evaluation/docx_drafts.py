"""Fill a COPY of an authoring DOCX with draft reference answers for human review.

Drafts are a review aid (dataset-governance.md, Step B): they are written into a separate
file, only into sections that are still empty, and never change the verification status.
Anything a human already wrote is left untouched and reported as skipped. A draft must be
reviewed and promoted to ``verified`` by the owner; this tool never changes the status.

Draft format (JSON, private, kept under data/evaluation/). A draft may also carry the question
itself; a question that is not in the document yet is then added as a new block (Step A
transcription + labels, for owner review):

    {"QUESTION Q2(a)": {
        "question": {"marks": "4", "question_type": "explanation", "original_page": "3",
                     "parent_context": "none", "text": "...", "figure_text": ""},
        "relevant_locations": [["os_notes_04", "13", "2"]],
        ...answer fields as below...}}

Answer fields:

    {"QUESTION Q1(a)": {
        "answer": [{"p": "paragraph"}, {"list": "bullet"}, {"table": [["h1", "h2"], ["a", "b"]]}],
        "key_points": ["point (2 marks)", "..."],
        "evidence": [["oosad_notes_01", "24", "Waterfall Development", "1, 2"]],
        "notes": "reviewer note (who drafted it, doubts, conflicts)",
        "answer_images": [{"path": "diagram.png", "caption": "Figure caption"}]}}

Answer images go into an empty ANSWER ASSETS section, each followed by its caption paragraph
(the converter reads the paragraph after an image as its caption).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.shared import Inches
from docx.table import Table
from docx.text.paragraph import Paragraph

from ai_answerme.evaluation.docx_numbering import restart_key_point_numbering
from ai_answerme.evaluation.docx_template import add_question_block

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DraftError(ValueError):
    pass


@dataclass
class DraftReport:
    filled: dict[str, list[str]] = field(default_factory=dict)
    skipped: dict[str, list[str]] = field(default_factory=dict)
    questions_without_draft: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)  # new question blocks appended to the copy


def _blocks(document):
    for child in document.element.body.iterchildren():
        if child.tag == f"{_W}p":
            yield Paragraph(child, document)
        elif child.tag == f"{_W}tbl":
            yield Table(child, document)


def _is_heading(block, level: int) -> bool:
    return isinstance(block, Paragraph) and block.style.name == f"Heading {level}"


def _sections(document) -> dict[str, dict[str, list]]:
    """{question heading: {section label: [heading paragraph, *content blocks]}}"""
    out: dict[str, dict[str, list]] = {}
    question = section = None
    for block in _blocks(document):
        if _is_heading(block, 1):
            label = block.text.strip()
            question = label if label.startswith("QUESTION ") else None
            section = None
            if question:
                if question in out:
                    raise DraftError(f"duplicate question heading: {question}")
                out[question] = {}
        elif question and _is_heading(block, 2):
            section = block.text.strip()
            out[question][section] = [block]
        elif question and section:
            out[question][section].append(block)
    return out


def _section_empty(blocks: list, has_header: bool = False) -> bool:
    """True if a section holds no human content (a grid's header row does not count)."""
    for b in blocks:
        if isinstance(b, Paragraph):
            if b.text.strip() or b._p.findall(f".//{_W}drawing"):
                return False
        else:
            rows = b.rows[1:] if has_header else b.rows
            if any(c.text.strip() for r in rows for c in r.cells):
                return False
    return True


def _answer_elements(document, items: list[dict]) -> list:
    elements = []
    for item in items:
        if "table" in item:
            elements.append(_new_table(document, item["table"]))
        elif "list" in item:
            elements.append(_new_paragraph(document, item["list"], "List Bullet"))
        else:
            elements.append(_new_paragraph(document, item["p"], None))
    return elements


def _insert_after(anchor_element, new_element):
    anchor_element.addnext(new_element)
    return new_element


def _new_paragraph(document, text: str, style: str | None):
    p = document.add_paragraph(text, style=style)
    p._p.getparent().remove(p._p)
    return p._p


def _new_table(document, rows: list[list[str]]):
    width = max(len(r) for r in rows)
    table = document.add_table(rows=len(rows), cols=width)
    table.style = document.tables[0].style if document.tables else table.style
    for r, row in enumerate(rows):
        for c in range(width):
            table.cell(r, c).text = row[c] if c < len(row) else ""
    table._tbl.getparent().remove(table._tbl)
    return table._tbl


def _image_elements(document, images: list[dict]) -> list:
    """Picture paragraph + caption paragraph per image (pictures at most 6 inches wide)."""
    elements = []
    for image in images:
        path = Path(image["path"])
        if not path.is_file():
            raise DraftError(f"answer image not found: {path}")
        p = document.add_paragraph()
        inline = p.add_run().add_picture(str(path))
        if inline.width > Inches(6):
            inline.height = int(inline.height * Inches(6) / inline.width)
            inline.width = Inches(6)
        p._p.getparent().remove(p._p)
        elements.append(p._p)
        elements.append(_new_paragraph(document, image["caption"], None))
    return elements


def _replace_content(document, section: list, new_elements: list) -> None:
    heading, *content = section
    for block in content:  # only called when the content is blank
        element = block._p if isinstance(block, Paragraph) else block._tbl
        element.getparent().remove(element)
    anchor = heading._p
    for element in new_elements:
        anchor = _insert_after(anchor, element)


def _fill_grid(section: list, rows: list[list[str]]) -> None:
    tables = [b for b in section[1:] if isinstance(b, Table)]
    if not tables:
        raise DraftError("expected a table in the section")
    table = tables[0]
    blank = [r for r in table.rows[1:] if not any(c.text.strip() for c in r.cells)]
    for values in rows:
        row = blank.pop(0) if blank else None
        if row is None:
            new_tr = copy.deepcopy(table.rows[-1]._tr)
            table._tbl.append(new_tr)
            row = table.rows[-1]
        for cell, value in zip(row.cells, values, strict=False):
            cell.text = value
    for row in blank:  # drop unused placeholder rows
        table._tbl.remove(row._tr)


def _set_field(section: list, name: str, value: str) -> bool:
    for b in section[1:]:
        if isinstance(b, Table):
            for row in b.rows:
                if row.cells[0].text.strip() == name:
                    if row.cells[1].text.strip():
                        return False
                    row.cells[1].text = value
                    return True
    return False


def _fill_question(document, secs: dict, draft: dict, filled: list, skipped: list) -> None:
    """Question metadata, context, text, figure text and relevant locations (empty only)."""
    q = draft["question"]
    for name in ("marks", "question_type", "original_page"):
        if q.get(name):
            ok = _set_field(secs["QUESTION METADATA"], name, str(q[name]))
            (filled if ok else skipped).append(f"QUESTION METADATA {name}")
    for label, key in (
        ("PARENT CONTEXT", "parent_context"),
        ("QUESTION TEXT", "text"),
        ("QUESTION FIGURE TEXT", "figure_text"),
    ):
        if not q.get(key):
            continue
        section = secs[label]
        if not _section_empty(section[1:]):
            skipped.append(label)
            continue
        lines = [line for line in q[key].split("\n") if line.strip()]
        _replace_content(document, section, [_new_paragraph(document, t, None) for t in lines])
        filled.append(label)
    if draft.get("relevant_locations"):
        section = secs["RELEVANT LOCATIONS"]
        if _section_empty(section[1:], has_header=True):
            _fill_grid(section, draft["relevant_locations"])
            filled.append("RELEVANT LOCATIONS")
        else:
            skipped.append("RELEVANT LOCATIONS")


def fill_drafts(source: Path, output: Path, drafts: dict, overwrite: bool = False) -> DraftReport:
    source, output = Path(source), Path(output)
    if output.resolve() == source.resolve():
        raise DraftError("refusing to write drafts into the original authoring document")
    if output.exists() and not overwrite:
        raise DraftError(f"{output} exists (use overwrite to replace a previous draft copy)")
    document = Document(str(source))
    existing = _sections(document)
    unknown = sorted(q for q, d in drafts.items() if q not in existing and not d.get("question"))
    if unknown:
        raise DraftError(f"drafts for questions not in the document: {unknown}")
    added = [q for q in drafts if q not in existing]
    for question in added:
        add_question_block(document, question.removeprefix("QUESTION "))
    sections = _sections(document)

    report = DraftReport(questions_without_draft=sorted(set(existing) - set(drafts)), added=added)
    for question, draft in drafts.items():
        secs = sections[question]
        filled: list[str] = []
        skipped: list[str] = []
        if draft.get("question"):
            _fill_question(document, secs, draft, filled, skipped)
        for label in ("REFERENCE ANSWER", "KEY POINTS", "EVIDENCE REFERENCES"):
            key = {"REFERENCE ANSWER": "answer", "KEY POINTS": "key_points"}.get(label, "evidence")
            if not draft.get(key):
                continue
            if label not in secs:
                raise DraftError(f"{question}: section {label} missing")
            section = secs[label]
            if not _section_empty(section[1:], has_header=label == "EVIDENCE REFERENCES"):
                skipped.append(label)
                continue
            if label == "REFERENCE ANSWER":
                _replace_content(document, section, _answer_elements(document, draft["answer"]))
            elif label == "KEY POINTS":
                points = [_new_paragraph(document, k, "List Number") for k in draft["key_points"]]
                _replace_content(document, section, points)
            else:
                _fill_grid(section, draft["evidence"])
            filled.append(label)
        if draft.get("answer_images"):
            section = secs["ANSWER ASSETS"]
            if _section_empty(section[1:]):
                _replace_content(
                    document, section, _image_elements(document, draft["answer_images"])
                )
                filled.append("ANSWER ASSETS")
            else:
                skipped.append("ANSWER ASSETS")
        if draft.get("notes"):
            ok = _set_field(secs["VERIFICATION"], "notes", draft["notes"])
            (filled if ok else skipped).append("VERIFICATION notes")
        report.filled[question] = filled
        report.skipped[question] = skipped

    restart_key_point_numbering(document)
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output))
    return report
