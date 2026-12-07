"""OCR of text inside lecture images (diagram labels, captions, screenshots).

Engine: RapidOCR (PP-OCR models) with its PyTorch backend on the CPU. RapidOCR is already
installed as a Docling dependency and its model files ship with the package, so this adds
no dependency and no download. OCR reads the words in a figure, not its arrows or layout,
so OCR'd figures keep the ``unextracted_visual`` flag.

Images are untrusted: the header is checked (format, pixel count) before decoding, only
raster formats are read, and any failure is reported as a status, never raised.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Callable
from dataclasses import dataclass

from PIL import Image

RASTER_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/gif", "image/bmp", "image/tiff"}

# (text, score) per detected line
OcrEngine = Callable[[Image.Image], list[tuple[str, float]]]


@dataclass(frozen=True)
class OcrResult:
    status: str  # ok | empty | unsupported_format | too_large | too_small | failed
    lines: tuple[str, ...] = ()
    mean_score: float | None = None
    detail: str | None = None

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def ocr_image(
    blob: bytes,
    content_type: str,
    engine: OcrEngine,
    min_score: float = 0.6,
    max_pixels: int = 25_000_000,
    min_side: int = 32,
) -> OcrResult:
    if content_type.lower() not in RASTER_TYPES:
        return OcrResult("unsupported_format", detail=content_type)
    try:
        with Image.open(io.BytesIO(blob)) as probe:  # lazy: reads the header only
            width, height = probe.size
            if width * height > max_pixels:
                return OcrResult("too_large", detail=f"{width}x{height}")
            if min(width, height) < min_side:
                return OcrResult("too_small", detail=f"{width}x{height}")
            image = probe.convert("RGB")
        found = engine(image)
    except Exception as exc:  # malformed image or engine error: report, never abort ingestion
        return OcrResult("failed", detail=f"{type(exc).__name__}: {exc}"[:200])
    kept = [(t.strip(), s) for t, s in found if t and t.strip() and s >= min_score]
    if not kept:
        return OcrResult("empty")
    mean = sum(s for _, s in kept) / len(kept)
    return OcrResult("ok", tuple(t for t, _ in kept), round(mean, 3))


class RapidOcrTorch:
    """Lazily created RapidOCR engine (PyTorch backend, CPU)."""

    def __init__(self):
        self._engine = None

    def _load(self):
        import numpy as np  # noqa: F401  (RapidOCR input type)
        from rapidocr import EngineType, RapidOCR

        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
        torch = EngineType.TORCH
        self._engine = RapidOCR(
            params={
                "Global.log_level": "warning",
                "Det.engine_type": torch,
                "Cls.engine_type": torch,
                "Rec.engine_type": torch,
            }
        )

    def __call__(self, image: Image.Image) -> list[tuple[str, float]]:
        import numpy as np

        if self._engine is None:
            self._load()
        result = self._engine(np.asarray(image))
        if result is None or result.txts is None:
            return []
        return [(str(t), float(s)) for t, s in zip(result.txts, result.scores, strict=True)]

    @staticmethod
    def version() -> str:
        from importlib.metadata import version

        return f"rapidocr {version('rapidocr')} (torch, PP-OCR models bundled)"
