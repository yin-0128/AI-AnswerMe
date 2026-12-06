"""SPIKE: time Docling PDF conversion on CPU vs CUDA (ADR-0006, speed section).

    python scripts/benchmarks/docling_speed.py --device cuda
    python scripts/benchmarks/docling_speed.py --device cpu --file tcpip_notes_02.pdf --pages 62 101

Prints seconds per page and peak GPU memory. Run a device once to warm up model caches;
the timed run excludes converter construction.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
NOTES = PROJECT_ROOT / "data/raw/lecture_notes/tcpip_internetworking"


def build_converter(device: str):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    try:
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    except ImportError:  # older docling layout
        from docling.datamodel.pipeline_options import AcceleratorDevice, AcceleratorOptions

    options = PdfPipelineOptions()
    options.accelerator_options = AcceleratorOptions(device=AcceleratorDevice(device))
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--device", choices=["cpu", "cuda"], required=True)
    parser.add_argument("--file", default="tcpip_notes_02.pdf")
    parser.add_argument("--pages", type=int, nargs=2, default=[62, 101])
    args = parser.parse_args()

    import torch

    converter = build_converter(args.device)
    path = NOTES / args.file
    first, last = args.pages
    converter.convert(str(path), page_range=(first, first))  # warm-up: load models
    if args.device == "cuda":
        torch.cuda.reset_peak_memory_stats()

    t0 = time.perf_counter()
    result = converter.convert(str(path), page_range=(first, last))
    elapsed = time.perf_counter() - t0
    n_pages = last - first + 1
    peak = torch.cuda.max_memory_allocated() / 2**20 if args.device == "cuda" else 0
    chars = len(result.document.export_to_markdown())
    print(
        f"device={args.device} file={args.file} pages={n_pages} seconds={elapsed:.1f} "
        f"s/page={elapsed / n_pages:.2f} peak_vram_MiB={peak:.0f} markdown_chars={chars}"
    )


if __name__ == "__main__":
    main()
