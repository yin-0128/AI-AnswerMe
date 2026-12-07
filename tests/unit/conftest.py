"""Synthetic fixtures for DOCX conversion tests (no private course data)."""

from __future__ import annotations

import io
import struct
import zlib
from pathlib import Path

import docx
import pytest
from docx.oxml import parse_xml

from ai_answerme.evaluation.docx_converter import ConversionPaths, DocxConverter

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"


def png_bytes(color: int = 0) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    raw = b"\x00" + bytes([color, color, color])
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


CONFIG = {
    "subjects": {
        "operating_systems": {"course_code": "UCCD2103", "title": "Operating Systems"},
        "oosad": {"course_code": "UCCD2003", "title": "OOSAD"},
    },
    "papers": {
        "UCCD2103_MAY2024": {"subject_id": "operating_systems", "split": "development"},
        "UCCD2103_MAY2025": {"subject_id": "operating_systems", "split": "validation"},
    },
}

PAPER = {
    "subject_id": "operating_systems",
    "course_code": "UCCD2103",
    "course_title": "Operating Systems",
    "year": "2024",
    "session": "MAY",
    "paper_id": "UCCD2103_MAY2024",
    "original_pdf": "UCCD2103_MAY2024.pdf",
}


def good_question(heading: str = "QUESTION Q1(a)", text: str | None = None) -> dict:
    return {
        "heading": heading,
        "metadata": {"marks": "5", "question_type": "explanation", "original_page": "2"},
        "parent_context": "Consider a uniprocessor system.",
        "question_text": text or "Explain the difference between a process and a thread.",
        "question_images": [],
        "relevant": [["os_notes_04", "12-13", "2"]],
        "answer": [
            "A process is a program in execution with its own address space.",
            "Threads share the address space of their process.",
        ],
        "key_points": [
            "Process has own address space (2 marks)",
            "Threads share resources (3 marks)",
        ],
        "evidence": [["os_notes_04", "12", "Processes", "1, 2"]],
        "answer_images": [],
        "verification": {"status": "draft"},
    }


def _field_table(document, values: dict) -> None:
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Field", "Value"
    for key, value in values.items():
        cells = table.add_row().cells
        cells[0].text, cells[1].text = key, value


def _grid(document, header: list[str], rows: list[list[str]]) -> None:
    table = document.add_table(rows=1, cols=len(header))
    for cell, text in zip(table.rows[0].cells, header, strict=True):
        cell.text = text
    for row in rows:
        for cell, text in zip(table.add_row().cells, row, strict=False):
            cell.text = text


def _images(document, images: list[tuple[bytes, str | None]]) -> None:
    for blob, caption in images:
        document.add_paragraph().add_run().add_picture(io.BytesIO(blob))
        if caption:
            document.add_paragraph(caption)


def build_doc(path: Path, paper: dict | None, questions: list[dict], hook=None) -> Path:
    document = docx.Document()
    document.add_paragraph("Instructions: ignored preamble.")
    if paper is not None:
        document.add_heading("PAPER METADATA", level=1)
        _field_table(document, paper)
    for q in questions:
        document.add_heading(q["heading"], level=1)
        document.add_heading("QUESTION METADATA", level=2)
        _field_table(document, q["metadata"])
        document.add_heading("PARENT CONTEXT", level=2)
        document.add_paragraph(q["parent_context"])
        document.add_heading("QUESTION TEXT", level=2)
        document.add_paragraph(q["question_text"])
        document.add_heading("QUESTION ASSETS", level=2)
        _images(document, q["question_images"])
        if q.get("figure_text") is not None:  # optional section
            document.add_heading("QUESTION FIGURE TEXT", level=2)
            document.add_paragraph(q["figure_text"])
        document.add_heading("RELEVANT LOCATIONS", level=2)
        _grid(document, ["source_id", "pages", "relevance"], q["relevant"])
        document.add_heading("REFERENCE ANSWER", level=2)
        for para in q["answer"]:
            document.add_paragraph(para)
        document.add_heading("KEY POINTS", level=2)
        for point in q["key_points"]:
            document.add_paragraph(point, style="List Number")
        document.add_heading("EVIDENCE REFERENCES", level=2)
        _grid(document, ["source_id", "page_or_slide", "section", "supports_points"], q["evidence"])
        document.add_heading("ANSWER ASSETS", level=2)
        _images(document, q["answer_images"])
        document.add_heading("VERIFICATION", level=2)
        _field_table(document, q["verification"])
    if hook:
        hook(document)
    document.save(str(path))
    return path


def add_equation(paragraph) -> None:
    paragraph._p.append(parse_xml(f'<m:oMath xmlns:m="{M_NS}"><m:r><m:t>x</m:t></m:r></m:oMath>'))


def make_floating(paragraph) -> None:
    for inline in paragraph._p.iter(f"{{{WP_NS}}}inline"):
        inline.tag = f"{{{WP_NS}}}anchor"


@pytest.fixture
def project(tmp_path: Path) -> ConversionPaths:
    root = tmp_path / "proj"
    notes = root / "data/raw/lecture_notes/operating_systems"
    notes.mkdir(parents=True)
    (notes / "os_notes_04.pptx").write_bytes(b"x")
    papers = root / "data/raw/past_year_papers/operating_systems"
    papers.mkdir(parents=True)
    (papers / "UCCD2103_MAY2024.pdf").write_bytes(b"%PDF")
    return ConversionPaths(
        project_root=root,
        raw_root=root / "data/raw",
        records_dir=root / "data/evaluation/records",
        assets_root=root / "data/assets",
        reports_dir=root / "reports/conversion",
    )


@pytest.fixture
def converter(project: ConversionPaths) -> DocxConverter:
    return DocxConverter(CONFIG, project)
