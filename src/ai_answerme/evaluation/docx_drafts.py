"""Fill a COPY of an authoring DOCX with draft reference answers for human review.

Drafts are a review aid (dataset-governance.md, Step B): they are written into a separate
file, only into sections that are still empty, and never change the verification status.
Anything a human already wrote is left untouched and reported as skipped. A draft must be
reviewed and promoted to ``verified`` by the owner in Word; this tool cannot do that.

Draft format (JSON, private, kept under data/evaluation/):

    {"QUESTION Q1(a)": {
        "answer": [{"p": "paragraph"}, {"list": "bullet"}, {"table": [["h1", "h2"], ["a", "b"]]}],
        "key_points": ["point (2 marks)", "..."],
        "evidence": [["oosad_notes_01", "24", "Waterfall Development", "1, 2"]],
        "notes": "reviewer note (who drafted it, doubts, conflicts)"}}
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from ai_answerme.evaluation.docx_numbering import restart_key_point_numbering

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DraftError(ValueError):
    pass


@dataclass
class DraftReport:
    filled: dict[str, list[str]] = field(default_factory=dict)
    skipped: dict[str, list[str]] = field(default_factory=dict)
    questions_without_draft: list[str] = field(default_factory=list)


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


def fill_drafts(source: Path, output: Path, drafts: dict, overwrite: bool = False) -> DraftReport:
    source, output = Path(source), Path(output)
    if output.resolve() == source.resolve():
        raise DraftError("refusing to write drafts into the original authoring document")
    if output.exists() and not overwrite:
        raise DraftError(f"{output} exists (use overwrite to replace a previous draft copy)")
    document = Document(str(source))
    sections = _sections(document)
    unknown = sorted(set(drafts) - set(sections))
    if unknown:
        raise DraftError(f"drafts for questions not in the document: {unknown}")

    report = DraftReport(questions_without_draft=sorted(set(sections) - set(drafts)))
    for question, draft in drafts.items():
        secs = sections[question]
        filled: list[str] = []
        skipped: list[str] = []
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
        if draft.get("notes"):
            ok = _set_field(secs["VERIFICATION"], "notes", draft["notes"])
            (filled if ok else skipped).append("VERIFICATION notes")
        report.filled[question] = filled
        report.skipped[question] = skipped

    restart_key_point_numbering(document)
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output))
    return report
