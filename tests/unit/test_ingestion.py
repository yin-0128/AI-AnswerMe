import json
import zipfile

import pytest
from docling_core.types.doc import (
    BoundingBox,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)
from pptx import Presentation

from ai_answerme.document_processing.normalise import deduplicate_page_elements, normalise_text
from ai_answerme.document_processing.notes_filter import classify_note
from ai_answerme.document_processing.pdf_extractor import elements_from_docling
from ai_answerme.document_processing.pptx_extractor import extract_pptx, meaningful_alt_text
from ai_answerme.domain.corpus import SourceDocument
from ai_answerme.ingestion.file_validation import UnsafeFileError, validate_source_file
from ai_answerme.ingestion.pipeline import IngestionPaths, IngestionPipeline, discover_sources

from .ingestion_fixtures import build_pptx

LIMITS = {
    "max_file_bytes": 10_000_000,
    "max_zip_entries": 5000,
    "max_uncompressed_bytes": 100_000_000,
    "max_pages": 1500,
}
CONFIG = {
    "config_version": "test-1",
    "subjects": ["oosad", "operating_systems"],
    "limits": LIMITS,
    "pdf": {"version": "p1", "parser": "docling", "device": "cpu", "do_ocr": False},
    "pptx": {"version": "x1", "parser": "python-pptx", "include_speaker_notes": True},
    "low_text_chars": 50,
}


# ------------------------------------------------------------------ file validation


def test_validation_accepts_real_formats(tmp_path):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.7\n...")
    assert validate_source_file(pdf, LIMITS) == "pdf"
    assert validate_source_file(build_pptx(tmp_path / "b.pptx"), LIMITS) == "pptx"


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("fake.pdf", b"PK\x03\x04not a pdf", "not a PDF"),
        ("fake.pptx", b"%PDF-1.7", "not a ZIP"),
        ("deck.pptm", b"PK", "unsupported file type"),
        ("empty.pdf", b"", "empty"),
    ],
)
def test_validation_rejects_mismatched_or_unsupported(tmp_path, name, content, message):
    path = tmp_path / name
    path.write_bytes(content)
    with pytest.raises(UnsafeFileError, match=message):
        validate_source_file(path, LIMITS)


def _zip(path, members):
    with zipfile.ZipFile(path, "w") as zf:
        for name in members:
            zf.writestr(name, "x")
    return path


def test_validation_rejects_macros_wrong_container_and_limits(tmp_path):
    macro = _zip(tmp_path / "m.pptx", ["ppt/presentation.xml", "ppt/vbaProject.bin"])
    with pytest.raises(UnsafeFileError, match="macros"):
        validate_source_file(macro, LIMITS)
    word = _zip(tmp_path / "w.pptx", ["word/document.xml"])
    with pytest.raises(UnsafeFileError, match="ppt/presentation.xml"):
        validate_source_file(word, LIMITS)
    many = _zip(tmp_path / "many.pptx", ["ppt/presentation.xml"] + [f"f{i}" for i in range(20)])
    with pytest.raises(UnsafeFileError, match="too many ZIP entries"):
        validate_source_file(many, {**LIMITS, "max_zip_entries": 10})
    big = tmp_path / "big.pdf"
    big.write_bytes(b"%PDF-" + b"0" * 100)
    with pytest.raises(UnsafeFileError, match="exceeds"):
        validate_source_file(big, {**LIMITS, "max_file_bytes": 50})


# ------------------------------------------------------------------ normalisation & notes


def test_normalise_only_touches_whitespace():
    raw = "ip  route add 10.0.0.0/8  \r\n\n\n\nmkdir -p a/b\vnext"
    assert normalise_text(raw) == "ip route add 10.0.0.0/8\n\nmkdir -p a/b\nnext"


def test_normalise_keeps_leading_indentation():
    assert normalise_text("Top\n    Level  two\n\tTabbed") == "Top\n    Level two\n  Tabbed"


@pytest.mark.parametrize(
    ("note", "keep"),
    [
        ("AST", False),
        ("Source: AST - modern OS", False),
        ("Discussed on following slides", False),
        (
            "This table may be difficult to read - refer to table 9.3 in textbook\n"
            "Animation on-click enlarges the image",
            False,
        ),
        ("An existing Windows thread is in one of six states", True),
        (
            "Movie icon links to animation: http://example.org/x\n\n"
            "The top part of the figure shows the deadlines of each periodic task.",
            True,
        ),
        ("   ", False),
    ],
)
def test_notes_filter(note, keep):
    assert classify_note(note)[0] is keep


# ------------------------------------------------------------------ PPTX extraction


def test_pptx_extraction_structure_and_provenance(tmp_path):
    ext = extract_pptx(build_pptx(tmp_path / "deck.pptx"), "oosad:deck")
    assert ext.slide_count == 4
    s1 = [e for e in ext.elements if e.page == 1]
    assert s1[0].type == "title" and s1[0].text == "Process States"
    assert all(e.heading_path == ["Process States"] for e in s1)
    texts = [e.text for e in s1 if e.type == "paragraph"]
    assert texts.index("UPPER BOX") < texts.index("LOWER BOX")  # reading order, not z-order
    assert any("  Ready -> Running" in t for t in texts)  # bullet level preserved
    assert "GROUPED TEXT" in texts  # groups recursed
    table = next(e for e in s1 if e.type == "table")
    assert table.table == [["Process", "Burst"], ["P1", "5"]]
    figure = next(e for e in s1 if e.type == "figure")
    assert figure.text == "Diagram of the five-state model"
    assert "unextracted_visual" in figure.flags
    notes = next(e for e in s1 if e.type == "speaker_notes")
    assert notes.extraction_method == "pptx_notes" and notes.order == len(s1) - 1
    assert s1[0].element_id == "oosad:deck#p1-e0"

    s2 = [e for e in ext.elements if e.page == 2]
    assert all(e.heading_path == ["Process States"] for e in s2)  # inherited
    assert [d.page for d in ext.dropped_notes] == [2]
    assert ext.dropped_notes[0].reason.startswith("only logistics")

    s3 = [e for e in ext.elements if e.page == 3]
    assert s3 and all("hidden_slide" in e.flags for e in s3)

    s4 = [e for e in ext.elements if e.page == 4]
    assert s4[0].type == "title" and s4[0].text == "Round-Robin"
    assert "title_inferred" in s4[0].flags
    assert all(e.heading_path == ["Round-Robin"] for e in s4)
    assert "4" not in [e.text for e in s4]  # slide-number box skipped
    assert [e.text for e in s4 if e.type == "paragraph"] == ["Uses preemption based on a clock"]
    fig4 = next(e for e in s4 if e.type == "figure")
    assert fig4.text == "" and fig4.raw_text == "Picture 2"  # default alt text is not content


@pytest.mark.parametrize(
    ("alt", "kept"),
    [
        ("Picture 2", False),
        ("Screen Clipping", False),
        ("Noname.jpg", False),
        ("Chapter_04_illus4", False),
        ("CAP1", False),
        ("12", False),
        (r"C:\Documents and Settings\u1\Local Settings\Temporary Internet Files\x.gif", False),
        ("/home/user/figures/scheduler diagram", False),
        ("A screenshot of a cell phone\n\nDescription generated with very high confidence", False),
        ("A close up of a logo\n\nDescription automatically generated", False),
        ("Diagram of the five-state model", True),
        ("Process moves from ready to running when dispatched", True),
    ],
)
def test_meaningful_alt_text(alt, kept):
    assert (meaningful_alt_text(alt) != "") is kept


def test_deduplication_keeps_first_and_flags_it(tmp_path):
    ext = extract_pptx(build_pptx(tmp_path / "deck.pptx"), "oosad:deck")
    kept = deduplicate_page_elements(ext.elements)
    repeated = [e for e in kept if e.page == 2 and e.text == "Repeated line"]
    assert len(repeated) == 1 and "deduplicated" in repeated[0].flags


# ------------------------------------------------------------------ Docling mapping (no models)


def _prov(page):
    bbox = BoundingBox(l=0, t=0, r=10, b=10, coord_origin=CoordOrigin.TOPLEFT)
    return ProvenanceItem(page_no=page, bbox=bbox, charspan=(0, 1))


def test_docling_mapping_headings_tables_pictures():
    doc = DoclingDocument(name="t")
    for n in (1, 2):
        doc.add_page(page_no=n, size=Size(width=720, height=540))
    doc.add_text(label=DocItemLabel.TEXT, text="ls  cat", prov=_prov(1))  # body before heading
    doc.add_heading(text="Useful commands:", prov=_prov(1))
    doc.add_text(label=DocItemLabel.PAGE_HEADER, text="UTAR banner", prov=_prov(1))
    cells = [
        TableCell(
            text=t,
            start_row_offset_idx=r,
            end_row_offset_idx=r + 1,
            start_col_offset_idx=c,
            end_col_offset_idx=c + 1,
        )
        for r, row in enumerate([["Vendor", "Term"], ["Cisco", "SPAN"]])
        for c, t in enumerate(row)
    ]
    doc.add_table(data=TableData(num_rows=2, num_cols=2, table_cells=cells), prov=_prov(2))
    doc.add_picture(prov=_prov(2))

    elements, warnings = elements_from_docling(doc, "tcpip_internetworking:n09")
    assert warnings == []
    p1 = [e for e in elements if e.page == 1]
    assert [e.type for e in p1] == ["paragraph", "heading"]  # page header skipped
    assert p1[0].text == "ls cat" and p1[0].raw_text == "ls  cat"
    assert all(e.heading_path == ["Useful commands:"] for e in p1)  # heading found even if late
    p2 = [e for e in elements if e.page == 2]
    assert p2[0].type == "table" and p2[0].table == [["Vendor", "Term"], ["Cisco", "SPAN"]]
    assert "| Cisco" in p2[0].text
    assert p2[1].type == "figure" and "unextracted_visual" in p2[1].flags
    assert all(e.heading_path == ["Useful commands:"] for e in p2)  # inherited
    assert all(e.extraction_method == "docling" and e.bbox for e in elements)


# ------------------------------------------------------------------ pipeline


@pytest.fixture
def corpus(tmp_path):
    raw = tmp_path / "data/raw"
    notes = raw / "lecture_notes"
    (notes / "oosad").mkdir(parents=True)
    (notes / "operating_systems").mkdir(parents=True)
    build_pptx(notes / "oosad/oosad_notes_01.pptx")
    build_pptx(notes / "operating_systems/os_notes_01.pptx")
    (notes / "oosad/.gitkeep").write_text("")
    (notes / "oosad/broken.pdf").write_bytes(b"PK not a pdf")
    papers = raw / "past_year_papers/oosad"
    papers.mkdir(parents=True)
    build_pptx(papers / "exam.pptx")  # must never be ingested
    return IngestionPaths(raw, tmp_path / "data/processed", tmp_path / "reports/ingestion")


def test_discovery_reads_only_lecture_notes(corpus):
    found = [p.name for _, p in discover_sources(corpus.raw_root, ["oosad", "operating_systems"])]
    assert found == ["broken.pdf", "oosad_notes_01.pptx", "os_notes_01.pptx"]


def test_pipeline_end_to_end_cache_and_reports(corpus):
    run = IngestionPipeline(CONFIG, corpus).run()
    status = {o.source_id: o.status for o in run.outcomes}
    assert status == {
        "oosad:broken": "rejected",
        "oosad:oosad_notes_01": "parsed",
        "operating_systems:os_notes_01": "parsed",
    }
    doc_path = corpus.processed_root / "documents/oosad/oosad_notes_01.json"
    doc = SourceDocument.model_validate_json(doc_path.read_text(encoding="utf-8"))
    assert doc.page_count == 4 and doc.relative_path == "lecture_notes/oosad/oosad_notes_01.pptx"
    assert [p.page for p in doc.pages] == [1, 2, 3, 4]
    assert "has_unextracted_visual" in doc.pages[2].flags
    assert len(doc.dropped_notes) == 1

    manifest = json.loads((corpus.processed_root / "corpus_manifest.json").read_text("utf-8"))
    assert len(manifest["documents"]) == 2 and manifest["excluded"][0]["status"] == "rejected"
    assert run.report_path.is_file() and "rejected" in run.report_path.read_text("utf-8")

    again = IngestionPipeline(CONFIG, corpus).run()
    assert {o.status for o in again.outcomes if o.status != "rejected"} == {"cached"}
    assert again.corpus_version == run.corpus_version  # deterministic

    deck = corpus.raw_root / "lecture_notes/oosad/oosad_notes_01.pptx"
    prs = Presentation(str(deck))
    prs.slides.add_slide(prs.slide_layouts[6])  # real content change -> new hash
    prs.save(str(deck))
    changed = IngestionPipeline(CONFIG, corpus).run(subjects=["oosad"])
    assert {o.source_id: o.status for o in changed.outcomes}["oosad:oosad_notes_01"] == "parsed"

    forced = IngestionPipeline({**CONFIG, "config_version": "test-2"}, corpus).run()
    assert {o.status for o in forced.outcomes if o.status != "rejected"} == {"parsed"}


def test_format_version_bump_reparses_and_changes_corpus_version(corpus):
    first = IngestionPipeline(CONFIG, corpus).run()
    bumped = IngestionPipeline({**CONFIG, "pptx": {**CONFIG["pptx"], "version": "x2"}}, corpus)
    second = bumped.run()
    assert {o.status for o in second.outcomes if o.status != "rejected"} == {"parsed"}
    assert second.corpus_version != first.corpus_version


def test_subject_limited_run_keeps_other_subjects_in_the_manifest(corpus):
    # A run limited to one subject used to rewrite corpus_manifest.json with only that
    # subject's files, so its corpus label covered part of the corpus (2026-12-10).
    full = IngestionPipeline(CONFIG, corpus).run()
    one = IngestionPipeline(CONFIG, corpus).run(subjects=["operating_systems"])
    manifest = json.loads((corpus.processed_root / "corpus_manifest.json").read_text("utf-8"))
    assert {d["source_id"] for d in manifest["documents"]} == {
        "oosad:oosad_notes_01",
        "operating_systems:os_notes_01",
    }
    assert one.corpus_version == full.corpus_version
    assert {o.source_id for o in one.outcomes} == {"operating_systems:os_notes_01"}
