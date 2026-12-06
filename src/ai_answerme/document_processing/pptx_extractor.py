"""PowerPoint extraction with python-pptx (ADR-0006).

Per slide, in reading order: the title placeholder first, then shapes sorted top-to-bottom,
left-to-right (groups recursed), tables as cell grids, SmartArt text from its data part,
pictures/charts/media as ``figure`` elements flagged ``unextracted_visual`` (alt text kept),
and finally speaker notes that pass the relevance filter. Slide number, footer and date
placeholders are skipped as boilerplate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

from ai_answerme.document_processing.normalise import normalise_text
from ai_answerme.document_processing.notes_filter import classify_note
from ai_answerme.domain.corpus import DroppedNote, Element

_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE}
_SKIP_TYPES = {PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE}
ROW_TOLERANCE_EMU = 228_600  # 0.25 inch: shapes whose tops are this close count as one row
TITLE_ZONE = 0.15  # inferred titles must start in the top 15% of the slide
MAX_TITLE_CHARS = 100
# Default or file-name alt text carries no meaning ("Picture 2", "Screen Clipping", "x.jpg").
_JUNK_ALT = re.compile(
    r"^(picture|image|graphic|screen ?clipping|content placeholder|object|cap|figure|"
    r"chapter[_ ]\w+)[\s_]*\d*$|^[\w\-. ]+\.(jpe?g|png|gif|bmp|emf|wmf|tiff?)$|^\d+$",
    re.IGNORECASE,
)
# Office auto-captions ("Description generated with very high confidence") are often wrong.
_MACHINE_ALT = re.compile(
    r"description (automatically )?generated|generated with .*confidence", re.IGNORECASE
)
_PATH_ALT = re.compile(r"^[a-z]:[/\\]|^/|[/\\](documents and settings|temp|users)[/\\]", re.I)


@dataclass
class PptxExtraction:
    slide_count: int
    elements: list[Element] = field(default_factory=list)
    dropped_notes: list[DroppedNote] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _placeholder_type(shape):
    if not shape.is_placeholder:
        return None
    try:
        return shape.placeholder_format.type
    except ValueError:
        return None


def _position(shape) -> tuple[int, int]:
    top = shape.top if shape.top is not None else 0
    left = shape.left if shape.left is not None else 0
    return top // ROW_TOLERANCE_EMU, left


def _frame_text(shape) -> str:
    lines = []
    for para in shape.text_frame.paragraphs:
        text = "".join(run.text for run in para.runs) if para.runs else para.text
        if text.strip():
            lines.append("  " * para.level + text)
    return "\n".join(lines)


def meaningful_alt_text(raw: str) -> str:
    """Return alt text only if it describes something (>= 3 words, not a default/file name)."""
    text = raw.strip()
    if not text or _JUNK_ALT.match(text) or len(text.split()) < 3:
        return ""
    if _MACHINE_ALT.search(text) or _PATH_ALT.search(text):
        return ""  # Office auto-captions are often wrong; paths are not descriptions
    return text


def _infer_title_shape(slide, slide_height: int):
    """Topmost single-line text box near the top of a slide that has no title placeholder."""
    candidates = []
    for shape in slide.shapes:
        if not shape.has_text_frame or shape.top is None:
            continue
        text = shape.text_frame.text.strip()
        single_line = "\n" not in text and "\v" not in text
        if text and single_line and len(text) <= MAX_TITLE_CHARS:
            if shape.top <= slide_height * TITLE_ZONE:
                candidates.append(shape)
    return min(candidates, key=lambda s: (s.top, s.left or 0)) if candidates else None


def _alt_text(shape) -> str:
    for el in shape._element.iter():
        if etree.QName(el).localname == "cNvPr":
            return (el.get("descr") or "").strip()
    return ""


def _smartart_text(shape, slide) -> str | None:
    """Text of a SmartArt diagram, read from its data part; None if not SmartArt."""
    rel_ids = shape._element.find(f".//{{{_DGM}}}relIds")
    if rel_ids is None:
        return None
    rid = rel_ids.get(f"{{{_R}}}dm")
    try:
        part = slide.part.related_part(rid)
    except KeyError:
        return ""
    root = etree.fromstring(part.blob)
    return "\n".join(t.text.strip() for t in root.iter(f"{{{_A}}}t") if t.text and t.text.strip())


def _walk(shapes):
    for shape in sorted(shapes, key=_position):
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _walk(shape.shapes)
        else:
            yield shape


def extract_pptx(path: Path, source_id: str, include_notes: bool = True) -> PptxExtraction:
    prs = Presentation(str(path))
    result = PptxExtraction(slide_count=len(prs.slides))
    slide_height = prs.slide_height or 6_858_000
    previous_title: list[str] = []

    for number, slide in enumerate(prs.slides, start=1):
        hidden = slide._element.get("show") == "0"
        items: list[dict] = []
        title = ""
        title_shape = None
        title_flags: list[str] = []

        for shape in slide.shapes:
            if _placeholder_type(shape) in _TITLE_TYPES and shape.has_text_frame:
                title = normalise_text(shape.text_frame.text)
                break
        if not title:
            title_shape = _infer_title_shape(slide, slide_height)
            if title_shape is not None:
                title = normalise_text(title_shape.text_frame.text)
                title_flags = ["title_inferred"]
        heading_path = [title] if title else previous_title
        if title:
            items.append(
                {"type": "title", "text": title, "method": "pptx_shape", "flags": title_flags}
            )
            previous_title = [title]

        for shape in _walk(slide.shapes):
            ph_type = _placeholder_type(shape)
            if (
                ph_type in _TITLE_TYPES
                or ph_type in _SKIP_TYPES
                or (title_shape is not None and shape.shape_id == title_shape.shape_id)
            ):
                continue
            if getattr(shape, "has_table", False) and shape.has_table:
                grid = [[normalise_text(c.text) for c in row.cells] for row in shape.table.rows]
                items.append({"type": "table", "table": grid, "method": "pptx_table"})
                continue
            smartart = _smartart_text(shape, slide)
            if smartart is not None:
                items.append(
                    {"type": "paragraph", "text": smartart, "method": "pptx_smartart"}
                    if smartart
                    else {
                        "type": "figure",
                        "text": "",
                        "method": "pptx_smartart",
                        "flags": ["unextracted_visual"],
                    }
                )
                continue
            if getattr(shape, "has_chart", False) and shape.has_chart:
                items.append(
                    {
                        "type": "figure",
                        "text": meaningful_alt_text(_alt_text(shape)),
                        "raw_text": _alt_text(shape) or None,
                        "method": "pptx_shape",
                        "flags": ["unextracted_visual", "chart"],
                    }
                )
                continue
            if shape.shape_type in (
                MSO_SHAPE_TYPE.PICTURE,
                MSO_SHAPE_TYPE.MEDIA,
                MSO_SHAPE_TYPE.EMBEDDED_OLE_OBJECT,
                MSO_SHAPE_TYPE.LINKED_PICTURE,
            ):
                items.append(
                    {
                        "type": "figure",
                        "text": meaningful_alt_text(_alt_text(shape)),
                        "raw_text": _alt_text(shape) or None,
                        "method": "pptx_shape",
                        "flags": ["unextracted_visual"],
                    }
                )
                continue
            if shape.has_text_frame:
                text = _frame_text(shape)
                if text.strip() == str(number):
                    continue  # slide-number text box (boilerplate)
                if text.strip():
                    items.append({"type": "paragraph", "text": text, "method": "pptx_shape"})

        if include_notes and slide.has_notes_slide:
            frame = slide.notes_slide.notes_text_frame
            note = frame.text if frame is not None else ""
            if note.strip():
                keep, reason = classify_note(note)
                if keep:
                    items.append({"type": "speaker_notes", "text": note, "method": "pptx_notes"})
                else:
                    result.dropped_notes.append(
                        DroppedNote(page=number, reason=reason, text=note.strip()[:500])
                    )

        for order, item in enumerate(items):
            raw = item.get("text")
            table = item.get("table")
            text = (
                "\n".join("| " + " | ".join(r) + " |" for r in table)
                if table is not None
                else normalise_text(raw or "")
            )
            flags = list(item.get("flags", []))
            if hidden:
                flags.append("hidden_slide")
            result.elements.append(
                Element(
                    element_id=f"{source_id}#p{number}-e{order}",
                    source_id=source_id,
                    page=number,
                    order=order,
                    type=item["type"],
                    text=text,
                    raw_text=item["raw_text"]
                    if "raw_text" in item
                    else (raw if raw is not None and raw != text else None),
                    table=table,
                    heading_path=list(heading_path),
                    extraction_method=item["method"],
                    flags=flags,
                )
            )
    return result
