"""Restart the KEY POINTS numbering at 1 in every QUESTION block of an authoring DOCX.

Word continues a numbered list across the whole document when every paragraph uses the same
list (the "List Number" style does), so the second question's key points would display as
4, 5, 6... The converter counts key points per question, and ``supports_points`` refers to
those per-question numbers, so the displayed numbers must restart too. Only numbering
properties are changed; text is never touched.
"""

from __future__ import annotations

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _num_id(paragraph: Paragraph) -> str | None:
    """numId of a paragraph's list: direct formatting first, then its style chain."""
    p_pr = paragraph._p.pPr
    if p_pr is not None and p_pr.numPr is not None and p_pr.numPr.numId is not None:
        return str(p_pr.numPr.numId.val)
    style = paragraph.style
    while style is not None:
        s_pr = style.element.pPr
        if s_pr is not None and s_pr.numPr is not None and s_pr.numPr.numId is not None:
            return str(s_pr.numPr.numId.val)
        style = style.base_style
    return None


def _ilvl(paragraph: Paragraph) -> int:
    p_pr = paragraph._p.pPr
    if p_pr is not None and p_pr.numPr is not None and p_pr.numPr.ilvl is not None:
        return int(p_pr.numPr.ilvl.val)
    return 0


def _new_restarting_num(numbering, num_id: str) -> int | None:
    """Add a w:num that reuses num_id's list definition but starts again at 1."""
    abstract = None
    for num in numbering.findall(qn("w:num")):
        if num.get(qn("w:numId")) == num_id:
            abstract = num.find(qn("w:abstractNumId")).get(qn("w:val"))
    if abstract is None:
        return None
    new_id = max(int(n.get(qn("w:numId"))) for n in numbering.findall(qn("w:num"))) + 1
    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(new_id))
    ref = OxmlElement("w:abstractNumId")
    ref.set(qn("w:val"), abstract)
    num.append(ref)
    for level in range(9):
        override = OxmlElement("w:lvlOverride")
        override.set(qn("w:ilvl"), str(level))
        start = OxmlElement("w:startOverride")
        start.set(qn("w:val"), "1")
        override.append(start)
        num.append(override)
    numbering.append(num)  # w:num elements follow all w:abstractNum elements
    return new_id


def _already_restarted(numbering, group: list[Paragraph], used: list[str | None]) -> bool:
    """True if the group already has its own list that starts at 1 (keeps re-runs no-ops)."""
    ids = {_num_id(p) for p in group}
    if len(ids) != 1:
        return False
    (num_id,) = ids
    if used.count(num_id) != len(group):
        return False
    for num in numbering.findall(qn("w:num")):
        if num.get(qn("w:numId")) == num_id:
            start = num.find(f"{qn('w:lvlOverride')}/{qn('w:startOverride')}")
            return start is not None and start.get(qn("w:val")) == "1"
    return False


def _set_num(paragraph: Paragraph, num_id: int, ilvl: int) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    num_pr = p_pr.get_or_add_numPr()
    num_pr.get_or_add_ilvl().val = ilvl
    num_pr.get_or_add_numId().val = num_id


def restart_key_point_numbering(document) -> int:
    """Give each question's KEY POINTS its own list starting at 1. Returns lists restarted."""
    groups: list[list[Paragraph]] = []
    in_key_points = False
    for child in document.element.body.iterchildren():
        if child.tag != f"{_W}p":
            in_key_points = False if child.tag == f"{_W}tbl" else in_key_points
            continue
        paragraph = Paragraph(child, document)
        style = paragraph.style.name if paragraph.style is not None else ""
        if style.startswith("Heading"):
            in_key_points = style == "Heading 2" and paragraph.text.strip() == "KEY POINTS"
            if in_key_points:
                groups.append([])
            continue
        if in_key_points and _num_id(paragraph) not in (None, "0"):
            groups[-1].append(paragraph)

    numbering = document.part.numbering_part.element
    restarted = 0
    used = [_num_id(p) for group in groups for p in group]
    for group in groups:
        if not group or _already_restarted(numbering, group, used):
            continue
        new_id = _new_restarting_num(numbering, _num_id(group[0]))
        if new_id is None:
            continue
        for paragraph in group:
            _set_num(paragraph, new_id, _ilvl(paragraph))
        restarted += 1
    return restarted
