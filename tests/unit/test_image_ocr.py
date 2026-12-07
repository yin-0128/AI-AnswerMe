import io

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from ai_answerme.document_processing.image_ocr import ocr_image
from ai_answerme.document_processing.pptx_extractor import OcrSettings, extract_pptx
from ai_answerme.ingestion.pipeline import IngestionPipeline

from .conftest import png_bytes
from .test_ingestion import CONFIG, corpus  # noqa: F401


def _png(size=(64, 64), color=(255, 255, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


class FakeOcr:
    def __init__(self, lines=(("Ready", 0.99), ("Blocked", 0.95)), fail=False):
        self.lines = list(lines)
        self.fail = fail
        self.calls = 0

    def __call__(self, image):
        self.calls += 1
        if self.fail:
            raise RuntimeError("engine crashed")
        return self.lines


def _deck(path, blobs, placeholder_blob=None):
    prs = Presentation()
    for blob in blobs:
        slide = prs.slides.add_slide(prs.slide_layouts[5])  # title only
        slide.shapes.title.text = "Process States"
        slide.shapes.add_picture(io.BytesIO(blob), Inches(1), Inches(2))
    if placeholder_blob is not None:
        slide = prs.slides.add_slide(prs.slide_layouts[8])  # picture with caption
        slide.shapes.title.text = "Seven-State Model"
        holder = next(p for p in slide.placeholders if p.placeholder_format.type == 18)
        holder.insert_picture(io.BytesIO(placeholder_blob))
    prs.save(str(path))
    return path


# --- ocr_image ---------------------------------------------------------------------------


def test_ocr_image_keeps_confident_lines():
    engine = FakeOcr([("Ready", 0.99), ("~", 0.2), ("Exit", 0.7)])
    result = ocr_image(_png(), "image/png", engine, min_score=0.6)
    assert result.status == "ok"
    assert result.lines == ("Ready", "Exit")
    assert result.mean_score == 0.845


def test_ocr_image_refuses_unsafe_or_unusable_input():
    engine = FakeOcr()
    assert ocr_image(b"x", "image/x-wmf", engine).status == "unsupported_format"
    assert ocr_image(_png((2000, 2000)), "image/png", engine, max_pixels=1000).status == (
        "too_large"
    )
    assert ocr_image(png_bytes(), "image/png", engine).status == "too_small"  # 1x1 pixel
    assert ocr_image(b"not an image", "image/png", engine).status == "failed"
    assert engine.calls == 0  # nothing reached the engine
    assert ocr_image(_png(), "image/png", FakeOcr(fail=True)).status == "failed"
    assert ocr_image(_png(), "image/png", FakeOcr([])).status == "empty"


# --- extractor ---------------------------------------------------------------------------


def test_picture_placeholder_becomes_a_figure(tmp_path):
    deck = _deck(tmp_path / "d.pptx", [], placeholder_blob=_png())
    ext = extract_pptx(deck, "os:d")
    figures = [e for e in ext.elements if e.type == "figure"]
    assert len(figures) == 1 and figures[0].page == 1
    assert figures[0].heading_path == ["Seven-State Model"]
    assert "unextracted_visual" in figures[0].flags


def test_ocr_text_added_to_figures_and_cached_per_image(tmp_path):
    same = _png()
    deck = _deck(tmp_path / "d.pptx", [same, same], placeholder_blob=_png(color=(0, 0, 0)))
    engine = FakeOcr()
    ext = extract_pptx(deck, "os:d", ocr=OcrSettings(engine))
    figures = [e for e in ext.elements if e.type == "figure"]
    assert len(figures) == 3
    assert engine.calls == 2  # the repeated image is read once
    fig = figures[0]
    assert fig.text == "[Figure text (OCR)]\nReady\nBlocked"
    assert fig.extraction_method == "ocr"
    assert fig.flags == ["unextracted_visual", "ocr_text"]
    assert ext.ocr_status == {"ok": 3}


def test_ocr_low_confidence_and_failures_are_flagged_not_fatal(tmp_path):
    deck = _deck(tmp_path / "d.pptx", [_png()])
    low = extract_pptx(deck, "os:d", ocr=OcrSettings(FakeOcr([("Rdy", 0.65)])))
    assert "ocr_low_confidence" in next(e for e in low.elements if e.type == "figure").flags

    broken = extract_pptx(deck, "os:d", ocr=OcrSettings(FakeOcr(fail=True)))
    fig = next(e for e in broken.elements if e.type == "figure")
    assert "ocr_failed" in fig.flags and fig.extraction_method == "pptx_shape"
    assert any("OCR failed" in w for w in broken.warnings)


def test_ocr_disabled_never_calls_engine(tmp_path):
    engine = FakeOcr()
    ext = extract_pptx(_deck(tmp_path / "d.pptx", [_png()]), "os:d")
    assert engine.calls == 0
    assert next(e for e in ext.elements if e.type == "figure").text == ""


def test_pipeline_uses_injected_ocr_when_enabled(corpus):  # noqa: F811
    cfg = {**CONFIG, "pptx": {**CONFIG["pptx"], "ocr": {"enabled": True}}}
    engine = FakeOcr()
    IngestionPipeline(cfg, corpus, ocr_engine=engine).run(subjects=["oosad"])
    assert engine.calls == 0  # fixture pictures are 1x1 px: too small to read
    docs = list((corpus.processed_root / "documents").rglob("*.json"))
    assert docs and all("+ OCR injected" in d.read_text("utf-8") for d in docs)
