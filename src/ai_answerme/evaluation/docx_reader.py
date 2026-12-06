"""Low-level DOCX reading: input safety checks and an ordered list of body blocks.

Only ordinary paragraphs, simple tables and inline PNG/JPEG images are extracted.
Everything else that can carry content (floating images, equations, text boxes,
SmartArt, charts, embedded objects, nested tables, content controls) is reported
in ``Block.unsupported`` so it is never silently discarded (CLAUDE.md §11.5).
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import docx
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

MAX_DOCX_BYTES = 50 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
MAX_ZIP_ENTRIES = 5_000
SUPPORTED_IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg"}

_NS = {
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "v": "urn:schemas-microsoft-com:vml",
}
_PICTURE_URI = "http://schemas.openxmlformats.org/drawingml/2006/picture"


class DocxInputError(Exception):
    """The input file is not a safe, readable .docx document."""


@dataclass
class ImageRef:
    rel_id: str
    blob: bytes
    content_type: str
    ext: str


@dataclass
class Block:
    """One top-level body element in document order."""

    index: int
    kind: str  # "paragraph" | "table" | "other"
    text: str = ""
    style: str = ""
    is_list: bool = False
    rows: list[list[str]] | None = None
    images: list[ImageRef] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.text.strip() and not self.images and not self.rows


def validate_docx_file(path: Path) -> None:
    """Reject files that are not plain .docx or that exceed safety limits (threat model T1-T4)."""
    if path.suffix.lower() != ".docx":
        raise DocxInputError(
            f"Expected a .docx file, got '{path.suffix}' (macro files are rejected)"
        )
    if not path.is_file():
        raise DocxInputError(f"File not found: {path}")
    if path.stat().st_size > MAX_DOCX_BYTES:
        raise DocxInputError(f"File exceeds {MAX_DOCX_BYTES // 1_048_576} MiB limit")
    if not zipfile.is_zipfile(path):
        raise DocxInputError("File is not a valid DOCX (ZIP) container")
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise DocxInputError("DOCX contains too many entries")
        if sum(i.file_size for i in infos) > MAX_UNCOMPRESSED_BYTES:
            raise DocxInputError("DOCX uncompressed size exceeds limit (possible ZIP bomb)")
        names = {i.filename for i in infos}
        if "word/document.xml" not in names:
            raise DocxInputError("Not a Word document: word/document.xml missing")
        if "word/vbaProject.bin" in names:
            raise DocxInputError("Document contains macros; macro-enabled files are rejected")


def _outside_fallback(el) -> bool:
    """Ignore mc:Fallback copies so legacy duplicates are not double-counted."""
    return not any(a.tag == f"{{{_NS['mc']}}}Fallback" for a in el.iterancestors())


def _scan_unsupported(el) -> list[str]:
    found: set[str] = set()
    checks = {
        f"{{{_NS['wp']}}}anchor": "floating image or shape (make it 'In line with text')",
        f"{{{_NS['m']}}}oMath": "Word equation (Office Math)",
        qn("w:txbxContent"): "text box",
        qn("w:object"): "embedded object (OLE)",
        f"{{{_NS['v']}}}imagedata": "legacy VML image",
        qn("w:sdt"): "content control",
    }
    for tag, label in checks.items():
        if any(_outside_fallback(e) for e in el.iter(tag)):
            found.add(label)
    for gd in el.iter(f"{{{_NS['a']}}}graphicData"):
        uri = gd.get("uri", "")
        if "diagram" in uri:
            found.add("SmartArt diagram")
        elif "chart" in uri:
            found.add("chart")
    return sorted(found)


def _inline_images(paragraph: Paragraph, part, unsupported: list[str]) -> list[ImageRef]:
    images: list[ImageRef] = []
    for inline in paragraph._p.iter(f"{{{_NS['wp']}}}inline"):
        if not _outside_fallback(inline):
            continue
        gd = inline.find(f".//{{{_NS['a']}}}graphicData")
        if gd is None or gd.get("uri") != _PICTURE_URI:
            continue  # charts/SmartArt are reported by _scan_unsupported
        blip = inline.find(f".//{{{_NS['a']}}}blip")
        rel_id = blip.get(f"{{{_NS['r']}}}embed") if blip is not None else None
        if not rel_id or rel_id not in part.related_parts:
            unsupported.append("linked (not embedded) image")
            continue
        img_part = part.related_parts[rel_id]
        ext = SUPPORTED_IMAGE_TYPES.get(img_part.content_type)
        if ext is None:
            unsupported.append(f"image format {img_part.content_type} (export as PNG)")
            continue
        images.append(ImageRef(rel_id, img_part.blob, img_part.content_type, ext))
    return images


def _is_list(paragraph: Paragraph) -> bool:
    ppr = paragraph._p.pPr
    has_numbering = ppr is not None and ppr.numPr is not None
    return has_numbering or "list" in (paragraph.style.name or "").lower()


def read_docx(path: Path) -> list[Block]:
    """Validate and read a DOCX into ordered blocks."""
    validate_docx_file(path)
    try:
        document = docx.Document(str(path))
    except Exception as exc:  # python-docx raises several unrelated types on corrupt input
        raise DocxInputError(f"Could not open DOCX: {exc}") from exc

    part = document.part
    blocks: list[Block] = []
    for index, child in enumerate(document.element.body.iterchildren()):
        if child.tag == qn("w:p"):
            p = Paragraph(child, document._body)
            unsupported = _scan_unsupported(child)
            images = _inline_images(p, part, unsupported)
            blocks.append(
                Block(
                    index=index,
                    kind="paragraph",
                    text=p.text.strip(),
                    style=p.style.name if p.style is not None else "",
                    is_list=_is_list(p),
                    images=images,
                    unsupported=unsupported,
                )
            )
        elif child.tag == qn("w:tbl"):
            table = Table(child, document._body)
            unsupported = _scan_unsupported(child)
            if any(True for _ in child.iter(qn("w:tbl")) if _ is not child):
                unsupported.append("nested table")
            if any(True for _ in child.iter(f"{{{_NS['wp']}}}inline")):
                unsupported.append("image inside table")
            rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            blocks.append(Block(index=index, kind="table", rows=rows, unsupported=unsupported))
        elif child.tag == qn("w:sectPr"):
            continue
        else:
            tag = child.tag.split("}")[-1]
            blocks.append(Block(index=index, kind="other", unsupported=[f"body element <{tag}>"]))
    return blocks
