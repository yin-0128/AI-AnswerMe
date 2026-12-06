"""PDF extraction with Docling (ADR-0006).

``build_docling_converter`` loads models (GPU if configured). ``elements_from_docling`` is a
pure mapping from a ``DoclingDocument`` to canonical elements, so it can be tested without
running any model.

Heading path: lecture PDFs are slide exports, so each page takes the first title/section
header found on that page. Docling sometimes emits the heading after the body on multi-column
slides, so position within the page is not used. Pages without a heading inherit the
previous page's heading.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path

from ai_answerme.document_processing.normalise import normalise_text
from ai_answerme.domain.corpus import Element

LABEL_MAP = {
    "title": "title",
    "section_header": "heading",
    "text": "paragraph",
    "paragraph": "paragraph",
    "list_item": "list_item",
    "table": "table",
    "picture": "figure",
    "chart": "figure",
    "caption": "caption",
    "code": "code",
    "formula": "equation",
    "footnote": "paragraph",
}
SKIP_LABELS = {"page_header", "page_footer"}


@dataclass
class PdfExtraction:
    page_count: int
    parser: str
    elements: list[Element] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def build_docling_converter(device: str, do_ocr: bool):
    """Create a Docling converter. Returns (converter, actual_device, warnings)."""
    import torch
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    try:
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    except ImportError:  # older docling layout
        from docling.datamodel.pipeline_options import AcceleratorDevice, AcceleratorOptions

    warnings: list[str] = []
    if device == "cuda" and not torch.cuda.is_available():
        warnings.append("CUDA requested but unavailable; Docling ran on CPU")
        device = "cpu"
    options = PdfPipelineOptions()
    options.do_ocr = do_ocr
    options.accelerator_options = AcceleratorOptions(device=AcceleratorDevice(device))
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    return converter, device, warnings


def _label(item) -> str:
    label = item.label
    return label.value if hasattr(label, "value") else str(label)


def elements_from_docling(doc, source_id: str) -> tuple[list[Element], list[str]]:
    """Map a DoclingDocument to canonical elements (pure function)."""
    from docling_core.types.doc import PictureItem, TableItem

    warnings: list[str] = []
    per_page: dict[int, list[dict]] = defaultdict(list)
    for item, _level in doc.iterate_items(with_groups=False):
        label = _label(item)
        if label in SKIP_LABELS:
            continue
        if not item.prov:
            warnings.append(f"item without page provenance skipped ({label})")
            continue
        prov = item.prov[0]
        el_type = LABEL_MAP.get(label)
        flags: list[str] = []
        if el_type is None:
            el_type = "paragraph"
            flags.append(f"unmapped_label:{label}")
        table = None
        if isinstance(item, TableItem):
            table = [[normalise_text(cell.text) for cell in row] for row in item.data.grid]
            raw = item.export_to_markdown(doc=doc)
        elif isinstance(item, PictureItem):
            raw = item.caption_text(doc) or ""
            flags.append("unextracted_visual")
        else:
            raw = getattr(item, "text", "") or ""
        bbox = prov.bbox.as_tuple() if prov.bbox is not None else None
        per_page[prov.page_no].append(
            {"type": el_type, "raw": raw, "table": table, "bbox": bbox, "flags": flags}
        )

    elements: list[Element] = []
    heading: list[str] = []
    for page in sorted(per_page):
        items = per_page[page]
        page_heading = next(
            (normalise_text(i["raw"]) for i in items if i["type"] in ("title", "heading")),
            None,
        )
        if page_heading:
            heading = [page_heading]
        for order, it in enumerate(items):
            text = it["raw"].strip() if it["table"] is not None else normalise_text(it["raw"])
            elements.append(
                Element(
                    element_id=f"{source_id}#p{page}-e{order}",
                    source_id=source_id,
                    page=page,
                    order=order,
                    type=it["type"],
                    text=text,
                    raw_text=it["raw"] if it["raw"] != text else None,
                    table=it["table"],
                    heading_path=list(heading),
                    bbox=it["bbox"],
                    extraction_method="docling",
                    flags=it["flags"],
                )
            )
    return elements, warnings


def extract_pdf(
    converter, device: str, path: Path, source_id: str, max_pages: int
) -> PdfExtraction:
    result = converter.convert(str(path), max_num_pages=max_pages)
    doc = result.document
    elements, warnings = elements_from_docling(doc, source_id)
    status = getattr(result.status, "value", str(result.status))
    if status != "success":
        warnings.append(f"Docling conversion status: {status}")
    return PdfExtraction(
        page_count=doc.num_pages(),
        parser=f"docling {version('docling')} ({device})",
        elements=elements,
        warnings=warnings,
    )
