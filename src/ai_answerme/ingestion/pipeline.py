"""Ingestion pipeline: lecture notes -> canonical documents + manifest + report.

Reads ONLY ``<raw_root>/lecture_notes/<subject_id>/`` (ADR-0002/0003; leakage prevention:
past-year papers, transcripts and evaluation data are never ingested). Each file is
validated, hashed, parsed (or reused from cache when hash and config version are unchanged),
and written to ``<processed_root>/documents/<subject_id>/<stem>.json``. One failing file
does not stop the run; it is reported.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from ai_answerme.document_processing.normalise import deduplicate_page_elements
from ai_answerme.domain.corpus import Element, PageSummary, SourceDocument
from ai_answerme.ingestion.file_validation import UnsafeFileError, validate_source_file


@dataclass
class IngestionPaths:
    raw_root: Path
    processed_root: Path
    reports_dir: Path


@dataclass
class FileOutcome:
    source_id: str
    subject_id: str
    filename: str
    status: str  # parsed | cached | failed | rejected
    seconds: float = 0.0
    sha256: str | None = None
    page_count: int = 0
    elements: int = 0
    zero_text_pages: list[int] = field(default_factory=list)
    low_text_pages: int = 0
    unextracted_visuals: int = 0
    dropped_notes: int = 0
    parser: str | None = None
    cache_key: str | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class IngestionRun:
    run_id: str
    config_version: str
    outcomes: list[FileOutcome] = field(default_factory=list)
    corpus_version: str | None = None
    warnings: list[str] = field(default_factory=list)
    report_path: Path | None = None

    @property
    def failed(self) -> list[FileOutcome]:
        return [o for o in self.outcomes if o.status in ("failed", "rejected")]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def discover_sources(raw_root: Path, subjects: list[str]) -> list[tuple[str, Path]]:
    """Approved corpus files only: lecture_notes/<subject>/*.pdf|*.pptx (non-recursive)."""
    corpus_root = (raw_root / "lecture_notes").resolve()
    found = []
    for subject in subjects:
        folder = corpus_root / subject
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.name.startswith(("~$", ".")) or not path.is_file():
                continue
            if path.suffix.lower() not in (".pdf", ".pptx", ".ppt", ".pptm", ".docx"):
                continue  # silently ignore unrelated files such as .gitkeep
            if corpus_root not in path.resolve().parents:
                continue  # never follow a path outside the corpus folder
            found.append((subject, path))
    return found


def page_summaries(elements: list[Element], page_count: int, low_text: int) -> list[PageSummary]:
    by_page: dict[int, list[Element]] = {}
    for el in elements:
        by_page.setdefault(el.page, []).append(el)
    summaries = []
    for page in range(1, page_count + 1):
        els = by_page.get(page, [])
        content = [e for e in els if e.type != "speaker_notes"]
        chars = sum(len(e.text) for e in content)
        flags = []
        if chars == 0:
            flags.append("zero_text")
        elif chars < low_text:
            flags.append("low_text")
        if any("unextracted_visual" in e.flags for e in els):
            flags.append("has_unextracted_visual")
        summaries.append(PageSummary(page=page, chars=chars, elements=len(els), flags=flags))
    return summaries


def _write_json_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".partial")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


class IngestionPipeline:
    def __init__(self, config: dict, paths: IngestionPaths, ocr_engine=None):
        self.config = config
        self.paths = paths
        self._docling = None  # (converter, device, warnings), built lazily
        self.ocr_engine = ocr_engine  # injected in tests; RapidOCR built lazily otherwise
        self._ocr_version = "injected"
        self._ocr_settings = None

    def _docling_converter(self):
        if self._docling is None:
            from ai_answerme.document_processing.pdf_extractor import build_docling_converter

            pdf_cfg = self.config["pdf"]
            self._docling = build_docling_converter(pdf_cfg["device"], pdf_cfg["do_ocr"])
        return self._docling

    def _ocr(self):
        """OCR settings for PPTX pictures, or None when ``pptx.ocr.enabled`` is false/absent."""
        cfg = self.config["pptx"].get("ocr") or {}
        if not cfg.get("enabled"):
            return None
        if self._ocr_settings is None:
            from ai_answerme.document_processing.pptx_extractor import OcrSettings

            if self.ocr_engine is None:
                from ai_answerme.document_processing.image_ocr import RapidOcrTorch

                if cfg.get("engine") != "rapidocr-torch":
                    raise ValueError(f"unknown OCR engine: {cfg.get('engine')}")
                self.ocr_engine = RapidOcrTorch()
                self._ocr_version = RapidOcrTorch.version()
            self._ocr_settings = OcrSettings(
                self.ocr_engine,
                cfg.get("min_score", 0.6),
                cfg.get("max_pixels", 25_000_000),
                cfg.get("min_side", 32),
            )
        return self._ocr_settings

    def cache_key(self, fmt: str) -> str:
        """Global config version + format-specific version: a PPTX-only change keeps PDF cache."""
        return f"{self.config['config_version']}/{self.config[fmt]['version']}"

    def _doc_path(self, subject: str, path: Path) -> Path:
        return self.paths.processed_root / "documents" / subject / f"{path.stem}.json"

    def _parse(
        self, subject: str, path: Path, source_id: str, fmt: str, sha: str, out: FileOutcome
    ):
        limits = self.config["limits"]
        warnings: list[str] = []
        dropped = []
        if fmt == "pptx":
            from ai_answerme.document_processing.pptx_extractor import extract_pptx

            ext = extract_pptx(
                path, source_id, self.config["pptx"]["include_speaker_notes"], self._ocr()
            )
            if ext.slide_count > limits["max_pages"]:
                raise UnsafeFileError(f"{ext.slide_count} slides exceed {limits['max_pages']}")
            elements, page_count, dropped = ext.elements, ext.slide_count, ext.dropped_notes
            parser = f"python-pptx {version('python-pptx')}"
            if self._ocr() is not None:
                parser += f" + OCR {self._ocr_version}"
            warnings += ext.warnings
        else:
            from ai_answerme.document_processing.pdf_extractor import extract_pdf

            converter, device, conv_warnings = self._docling_converter()
            warnings += conv_warnings
            ext = extract_pdf(converter, device, path, source_id, limits["max_pages"])
            elements, page_count, parser = ext.elements, ext.page_count, ext.parser
            warnings += ext.warnings

        elements = deduplicate_page_elements(elements)
        doc = SourceDocument(
            source_id=source_id,
            subject_id=subject,
            filename=path.name,
            relative_path=path.relative_to(self.paths.raw_root).as_posix(),
            sha256=sha,
            file_format=fmt,
            page_count=page_count,
            parser=parser,
            parser_config_version=self.cache_key(fmt),
            ingested_at=datetime.now(UTC),
            elements=elements,
            pages=page_summaries(elements, page_count, self.config["low_text_chars"]),
            dropped_notes=dropped,
            warnings=warnings,
        )
        return doc

    def _summarise(self, doc: SourceDocument, out: FileOutcome) -> None:
        out.page_count = doc.page_count
        out.elements = len(doc.elements)
        out.zero_text_pages = [p.page for p in doc.pages if "zero_text" in p.flags]
        out.low_text_pages = sum(1 for p in doc.pages if "low_text" in p.flags)
        out.unextracted_visuals = sum(
            1 for e in doc.elements if "unextracted_visual" in e.flags and not e.text
        )
        out.dropped_notes = len(doc.dropped_notes)
        out.parser = doc.parser
        out.cache_key = doc.parser_config_version
        out.warnings = list(doc.warnings)

    def run(self, subjects: list[str] | None = None, force: bool = False) -> IngestionRun:
        subjects = subjects or self.config["subjects"]
        run = IngestionRun(
            run_id=datetime.now().strftime("%Y%m%d-%H%M%S"),
            config_version=self.config["config_version"],
        )
        hashes: dict[str, str] = {}
        for subject, path in discover_sources(self.paths.raw_root, subjects):
            source_id = f"{subject}:{path.stem}"
            out = FileOutcome(source_id, subject, path.name, status="parsed")
            t0 = time.perf_counter()
            try:
                fmt = validate_source_file(path, self.config["limits"])
                out.sha256 = sha256_file(path)
                if out.sha256 in hashes:
                    run.warnings.append(
                        f"{source_id} has identical content to {hashes[out.sha256]}"
                    )
                hashes[out.sha256] = source_id
                doc_path = self._doc_path(subject, path)
                cached = None
                if doc_path.is_file() and not force:
                    cached = SourceDocument.model_validate_json(doc_path.read_text("utf-8"))
                    if (cached.sha256, cached.parser_config_version) != (
                        out.sha256,
                        self.cache_key(fmt),
                    ):
                        cached = None
                if cached is not None:
                    out.status = "cached"
                    doc = cached
                else:
                    doc = self._parse(subject, path, source_id, fmt, out.sha256, out)
                    _write_json_atomic(doc_path, doc.model_dump_json(indent=1))
                self._summarise(doc, out)
            except UnsafeFileError as exc:
                out.status, out.error = "rejected", str(exc)
            except Exception as exc:  # parser failures must not stop the run (threat model T1)
                out.status, out.error = "failed", f"{type(exc).__name__}: {exc}"[:500]
            out.seconds = round(time.perf_counter() - t0, 2)
            run.outcomes.append(out)
            print(
                f"{out.status:8} {out.seconds:7.1f}s  {source_id}"
                + (f"  {out.error}" if out.error else "")
            )

        others = [s for s in self.config["subjects"] if s not in subjects]
        self._write_manifest(run, self._stored_outcomes(others))
        self._write_report(run)
        return run

    def _stored_outcomes(self, subjects: list[str]) -> list[FileOutcome]:
        """Already processed documents of subjects this run did not cover.

        A subject-limited run still writes a manifest of the whole corpus, so its corpus
        version equals a full run's. Only documents whose source file still exists count."""
        out = []
        for subject, path in discover_sources(self.paths.raw_root, subjects):
            doc_path = self._doc_path(subject, path)
            if not doc_path.is_file():
                continue
            doc = SourceDocument.model_validate_json(doc_path.read_text("utf-8"))
            out.append(
                FileOutcome(
                    doc.source_id,
                    subject,
                    path.name,
                    status="cached",
                    sha256=doc.sha256,
                    page_count=doc.page_count,
                    elements=len(doc.elements),
                    parser=doc.parser,
                    cache_key=doc.parser_config_version,
                )
            )
        return out

    def _write_manifest(self, run: IngestionRun, stored: list[FileOutcome] | None = None) -> None:
        ok = sorted(
            (o for o in [*run.outcomes, *(stored or [])] if o.status in ("parsed", "cached")),
            key=lambda o: o.source_id,
        )
        key = "\n".join(f"{o.source_id}:{o.sha256}:{o.cache_key}" for o in ok)
        run.corpus_version = hashlib.sha256(key.encode()).hexdigest()[:12]
        documents_dir = self.paths.processed_root / "documents"
        known = {f"{o.subject_id}/{Path(o.filename).stem}.json" for o in [*run.outcomes, *ok]}
        if documents_dir.is_dir():
            for stale in sorted(documents_dir.rglob("*.json")):
                rel = stale.relative_to(documents_dir).as_posix()
                if rel not in known:
                    run.warnings.append(f"processed document without a source file: {rel}")
        manifest = {
            "corpus_version": run.corpus_version,
            "config_version": run.config_version,
            "run_id": run.run_id,
            "documents": [
                {
                    "source_id": o.source_id,
                    "subject_id": o.subject_id,
                    "filename": o.filename,
                    "sha256": o.sha256,
                    "page_count": o.page_count,
                    "elements": o.elements,
                    "parser": o.parser,
                    "path": f"documents/{o.subject_id}/{Path(o.filename).stem}.json",
                }
                for o in ok
            ],
            "excluded": [
                {"source_id": o.source_id, "status": o.status, "error": o.error} for o in run.failed
            ],
        }
        _write_json_atomic(
            self.paths.processed_root / "corpus_manifest.json",
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        )

    def _write_report(self, run: IngestionRun) -> None:
        self.paths.reports_dir.mkdir(parents=True, exist_ok=True)
        base = self.paths.reports_dir / run.run_id
        (base.with_suffix(".json")).write_text(
            json.dumps(
                {
                    "run_id": run.run_id,
                    "corpus_version": run.corpus_version,
                    "config_version": run.config_version,
                    "warnings": run.warnings,
                    "files": [o.__dict__ for o in run.outcomes],
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        counts: dict[str, int] = {}
        for o in run.outcomes:
            counts[o.status] = counts.get(o.status, 0) + 1
        lines = [
            f"# Ingestion report {run.run_id}",
            "",
            f"- Config: `{run.config_version}` · Corpus version: `{run.corpus_version}`",
            f"- Files: {len(run.outcomes)} · {counts}",
            f"- Pages/slides: {sum(o.page_count for o in run.outcomes)} · "
            f"Elements: {sum(o.elements for o in run.outcomes)} · "
            f"Zero-text pages: {sum(len(o.zero_text_pages) for o in run.outcomes)} · "
            f"Unextracted visuals: {sum(o.unextracted_visuals for o in run.outcomes)} · "
            f"Dropped speaker notes: {sum(o.dropped_notes for o in run.outcomes)}",
            "",
            "| source | status | s | pages | elements | zero-text pages | low-text | "
            "visuals w/o text | notes dropped | parser |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for o in run.outcomes:
            zero = ", ".join(map(str, o.zero_text_pages[:15])) + (
                " …" if len(o.zero_text_pages) > 15 else ""
            )
            lines.append(
                f"| {o.source_id} | {o.status} | {o.seconds} | {o.page_count} | {o.elements} | "
                f"{zero} | {o.low_text_pages} | {o.unextracted_visuals} | {o.dropped_notes} | "
                f"{o.parser or ''} |"
            )
        problems = [f"- **{o.source_id}** {o.status}: {o.error}" for o in run.failed]
        problems += [f"- {o.source_id}: {w}" for o in run.outcomes for w in o.warnings]
        problems += [f"- {w}" for w in run.warnings]
        lines += ["", "## Problems and warnings", ""] + (problems or ["- none"])
        base.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        run.report_path = base.with_suffix(".md")
