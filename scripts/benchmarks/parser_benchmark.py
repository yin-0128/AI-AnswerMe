"""SPIKE: compare lecture-note parsers on known problem pages (ingestion-design.md §3).

Not production code. It measures Docling against PyMuPDF (PDF) and python-pptx (PPTX)
on a fixed sample, and writes per-page outputs for human inspection.

    python scripts/benchmarks/parser_benchmark.py   # -> reports/benchmarks/parsers-<date>/

Outputs (private: they contain course text, reports/ is git-ignored):
    pages/<parser>/<file>_p<NNN>.md   extracted text per page or slide
    summary.csv                        one row per (parser, file, page)
    summary.md                         aggregates + timings + environment
"""

from __future__ import annotations

import csv
import platform
import re
import statistics
import sys
import time
from collections import Counter
from datetime import date
from importlib.metadata import version
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
NOTES = PROJECT_ROOT / "data/raw/lecture_notes"

# Fixed sample: known problems (ingestion-design.md §1) + pages labelled relevant in eval-all-v0.2.
SAMPLE: dict[str, list[int]] = {
    # TCP/IP PDFs
    "tcpip_internetworking/tcpip_notes_09.pdf": [16],  # letter-spaced command
    "tcpip_internetworking/tcpip_notes_10.pdf": [22, 32, 66],  # garbled text
    "tcpip_internetworking/tcpip_notes_12.pdf": [14],  # duplicated runs
    "tcpip_internetworking/tcpip_notes_05.pdf": [31],  # duplicated runs
    "tcpip_internetworking/tcpip_notes_11.pdf": [40],  # duplicated runs
    "tcpip_internetworking/tcpip_notes_13.pdf": [35],  # image-only page
    "tcpip_internetworking/tcpip_notes_04.pdf": [5, 20, 40],  # 45k micro-images
    "tcpip_internetworking/tcpip_notes_01.pdf": [54, 55, 56, 62],  # low-text + eval-relevant
    "tcpip_internetworking/tcpip_notes_02.pdf": [62, 64, 70, 77, 101],  # eval-relevant
    # OS PPTX
    "operating_systems/os_notes_02.pptx": [20, 28, 32, 33, 37],  # eval-relevant
    "operating_systems/os_notes_06.pptx": [14, 19, 20],  # eval-relevant
    "operating_systems/os_notes_08.pptx": [],  # filled at runtime: zero-text slides
    "operating_systems/os_notes_11.pptx": [],  # filled at runtime: SmartArt slides
    # OOSAD PPTX
    "oosad/oosad_notes_01.pptx": [23, 24, 40, 52],  # eval-relevant
    "oosad/oosad_notes_03.pptx": [44, 45, 47, 50],  # eval-relevant (formulas)
    "oosad/oosad_notes_05.pptx": [13],  # eval-relevant
}

SPACED_RE = re.compile(r"(?:\b[a-zA-Z]\s){4,}[a-zA-Z]\b")


def page_metrics(text: str) -> dict:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    long_lines = [ln for ln in lines if len(ln) > 8]
    dups = sum(c - 1 for c in Counter(long_lines).values() if c > 1)
    return {
        "chars": len(text.strip()),
        "lines": len(lines),
        "dup_lines": dups,
        "spaced_runs": len(SPACED_RE.findall(text)),
        "table_rows": sum(1 for ln in lines if ln.startswith("|") and ln.endswith("|")),
    }


# ----------------------------------------------------------------------------- parsers


def pymupdf_pages(path: Path, pages: list[int]) -> tuple[dict[int, str], float]:
    import fitz

    t0 = time.perf_counter()
    out = {}
    with fitz.open(path) as doc:
        for p in pages:
            out[p] = doc[p - 1].get_text("text")
    return out, time.perf_counter() - t0


def pptx_slides(path: Path, slides: list[int]) -> tuple[dict[int, str], float]:
    """python-pptx: titles, text frames (recursing groups), tables, speaker notes."""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    def walk(shapes):
        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from walk(shape.shapes)
            else:
                yield shape

    t0 = time.perf_counter()
    prs = Presentation(str(path))
    out = {}
    for n in slides:
        slide = prs.slides[n - 1]
        parts = []
        for shape in walk(slide.shapes):
            if shape.has_text_frame and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text.strip())
            elif getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append("| " + " | ".join(c.text.strip() for c in row.cells) + " |")
            elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                parts.append("[picture]")
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            parts.append("[notes] " + slide.notes_slide.notes_text_frame.text.strip())
        out[n] = "\n".join(parts)
    return out, time.perf_counter() - t0


def docling_pages(converter, path: Path, pages: list[int]) -> tuple[dict[int, str], float]:
    t0 = time.perf_counter()
    if path.suffix == ".pdf":
        result = converter.convert(str(path), page_range=(min(pages), max(pages)))
    else:
        result = converter.convert(str(path))
    elapsed = time.perf_counter() - t0
    doc = result.document
    return {p: doc.export_to_markdown(page_no=p) for p in pages}, elapsed


def auto_select_slides(path: Path, kind: str, limit: int = 3) -> list[int]:
    from pptx import Presentation

    prs = Presentation(str(path))
    picked = []
    for i, slide in enumerate(prs.slides, 1):
        xml = slide._element.xml
        has_text = any(s.has_text_frame and s.text_frame.text.strip() for s in slide.shapes)
        if (kind == "zero_text" and not has_text) or (kind == "smartart" and "diagram" in xml):
            picked.append(i)
        if len(picked) >= limit:
            break
    return picked


# ----------------------------------------------------------------------------- main


def main() -> int:
    out_dir = PROJECT_ROOT / f"reports/benchmarks/parsers-{date.today().isoformat()}"
    out_dir.mkdir(parents=True, exist_ok=True)

    sample = dict(SAMPLE)
    sample["operating_systems/os_notes_08.pptx"] = auto_select_slides(
        NOTES / "operating_systems/os_notes_08.pptx", "zero_text"
    )
    sample["operating_systems/os_notes_11.pptx"] = auto_select_slides(
        NOTES / "operating_systems/os_notes_11.pptx", "smartart"
    )

    from docling.document_converter import DocumentConverter

    t0 = time.perf_counter()
    converter = DocumentConverter()
    init_s = time.perf_counter() - t0

    rows, timings = [], []
    for rel, pages in sample.items():
        if not pages:
            print(f"skip {rel}: no pages selected")
            continue
        path = NOTES / rel
        baseline = pymupdf_pages if path.suffix == ".pdf" else pptx_slides
        base_name = "pymupdf" if path.suffix == ".pdf" else "python-pptx"
        for name, fn in ((base_name, baseline), ("docling", None)):
            try:
                if fn is None:
                    texts, secs = docling_pages(converter, path, pages)
                else:
                    texts, secs = fn(path, pages)
                error = ""
            except Exception as exc:  # spike: record the failure and keep going
                texts, secs, error = {}, 0.0, f"{type(exc).__name__}: {exc}"[:200]
            timings.append((name, path.name, len(pages), round(secs, 2), error))
            print(f"{name:12} {path.name:22} pages={pages} {secs:6.2f}s {error}")
            for p in pages:
                text = texts.get(p, "")
                page_dir = out_dir / "pages" / name
                page_dir.mkdir(parents=True, exist_ok=True)
                (page_dir / f"{path.stem}_p{p:03d}.md").write_text(text, encoding="utf-8")
                rows.append({"parser": name, "file": path.name, "page": p, **page_metrics(text)})

    with (out_dir / "summary.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    def agg(parser: str, kind: str, key: str) -> str:
        vals = [r[key] for r in rows if r["parser"] == parser and r["file"].endswith(kind)]
        return f"{sum(vals)}" if key != "chars" else f"{statistics.median(vals):.0f}"

    md = [
        f"# Parser benchmark (spike) — {date.today().isoformat()}",
        "",
        f"- Python {platform.python_version()} on {platform.platform()}",
        f"- docling {version('docling')}, pymupdf {version('pymupdf')}, "
        f"python-pptx {version('python-pptx')}, torch {version('torch')}",
        f"- Docling converter init: {init_s:.1f}s",
        "",
        "## Aggregates (sampled pages)",
        "",
        "| parser | kind | pages | median chars | dup lines | spaced runs | table rows |",
        "|---|---|---|---|---|---|---|",
    ]
    for parser, kind in (
        ("pymupdf", ".pdf"),
        ("docling", ".pdf"),
        ("python-pptx", ".pptx"),
        ("docling", ".pptx"),
    ):
        n = sum(1 for r in rows if r["parser"] == parser and r["file"].endswith(kind))
        if n:
            md.append(
                f"| {parser} | {kind} | {n} | {agg(parser, kind, 'chars')} | "
                f"{agg(parser, kind, 'dup_lines')} | {agg(parser, kind, 'spaced_runs')} | "
                f"{agg(parser, kind, 'table_rows')} |"
            )
    md += [
        "",
        "## Timings",
        "",
        "| parser | file | pages | seconds | error |",
        "|---|---|---|---|---|",
    ]
    md += [f"| {a} | {b} | {c} | {d} | {e} |" for a, b, c, d, e in timings]
    (out_dir / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nWrote {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
