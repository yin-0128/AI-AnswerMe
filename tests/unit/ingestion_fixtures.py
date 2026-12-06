"""Synthetic PowerPoint fixtures for ingestion tests (no course material)."""

from __future__ import annotations

import io
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches

from .conftest import png_bytes


def build_pptx(path: Path) -> Path:
    """Four slides: titles (placeholder and inferred), order, groups, tables, pictures, notes."""
    prs = Presentation()
    title_body = prs.slide_layouts[1]  # Title and Content
    blank = prs.slide_layouts[6]

    # Slide 1: title + body with levels; a lower text box added BEFORE an upper one;
    # a group; a table; a picture with alt text; substantive notes.
    s1 = prs.slides.add_slide(title_body)
    s1.shapes.title.text = "Process States"
    body = s1.placeholders[1].text_frame
    body.text = "A process moves between states."
    p = body.add_paragraph()
    p.text = "Ready -> Running"
    p.level = 1
    low = s1.shapes.add_textbox(Inches(1), Inches(6), Inches(4), Inches(0.5))
    low.text_frame.text = "LOWER BOX"
    high = s1.shapes.add_textbox(Inches(1), Inches(1.6), Inches(4), Inches(0.5))
    high.text_frame.text = "UPPER BOX"
    g = s1.shapes.add_group_shape()
    inner = g.shapes.add_textbox(Inches(5), Inches(3), Inches(2), Inches(0.5))
    inner.text_frame.text = "GROUPED TEXT"
    table = s1.shapes.add_table(2, 2, Inches(1), Inches(4), Inches(4), Inches(1)).table
    for r, row in enumerate([["Process", "Burst"], ["P1", "5"]]):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    pic = s1.shapes.add_picture(io.BytesIO(png_bytes()), Inches(7), Inches(5))
    pic._element.nvPicPr.cNvPr.set("descr", "Diagram of the five-state model")
    s1.notes_slide.notes_text_frame.text = (
        "The scheduler selects a ready process and dispatches it to the processor."
    )

    # Slide 2: no title (inherits heading), duplicate text boxes, logistics-only notes.
    s2 = prs.slides.add_slide(blank)
    for top in (3, 4):  # below the title zone, so no title is inferred
        box = s2.shapes.add_textbox(Inches(1), Inches(top), Inches(4), Inches(0.5))
        box.text_frame.text = "Repeated   line"
    s2.notes_slide.notes_text_frame.text = "AST"

    # Slide 3: hidden slide with a picture only.
    s3 = prs.slides.add_slide(blank)
    s3.shapes.add_picture(io.BytesIO(png_bytes()), Inches(1), Inches(1))
    s3._element.set("show", "0")

    # Slide 4: blank layout like the OS decks: title as a top text box, slide-number box,
    # picture whose alt text is only a default name.
    s4 = prs.slides.add_slide(blank)
    t = s4.shapes.add_textbox(Inches(0.5), Inches(0), Inches(8), Inches(0.8))
    t.text_frame.text = "Round-Robin"
    b = s4.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(8), Inches(2))
    b.text_frame.text = "Uses preemption based on a clock"
    n = s4.shapes.add_textbox(Inches(9), Inches(7), Inches(0.5), Inches(0.4))
    n.text_frame.text = "4"
    pic4 = s4.shapes.add_picture(io.BytesIO(png_bytes()), Inches(5), Inches(4))
    pic4._element.nvPicPr.cNvPr.set("descr", "Picture 2")

    prs.save(str(path))
    return path
