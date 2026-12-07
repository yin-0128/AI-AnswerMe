"""Convert a controlled Word authoring document into ``eval-record/0.1`` JSONL.

Template: docs/data/docx-authoring-template.md. One DOCX per exam paper.

A successful conversion only means the document is technically valid. It does
**not** mean the academic content is correct or approved.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from ai_answerme.domain.evaluation import (
    QUESTION_TYPES,
    VERIFICATION_STATUSES,
    EvalRecord,
    VisualAsset,
)
from ai_answerme.evaluation.docx_reader import Block, read_docx

PAPER_LABEL = "PAPER METADATA"
SECTION_LABELS = (
    "QUESTION METADATA",
    "PARENT CONTEXT",
    "QUESTION TEXT",
    "QUESTION ASSETS",
    "QUESTION FIGURE TEXT",
    "RELEVANT LOCATIONS",
    "REFERENCE ANSWER",
    "KEY POINTS",
    "EVIDENCE REFERENCES",
    "ANSWER ASSETS",
    "VERIFICATION",
)
# Optional sections: no "missing" warning (documents authored before they existed stay clean).
OPTIONAL_LABELS = frozenset({"QUESTION FIGURE TEXT"})
QUESTION_HEADING_RE = re.compile(r"^QUESTION\s+Q(\d+)((?:\([A-Za-z0-9]+\))*)$")
_SUBPART_RE = re.compile(r"\(([A-Za-z0-9]+)\)")
_MARKS_RE = re.compile(r"^(\d+)(?:\s*marks?)?$", re.IGNORECASE)
_KEY_POINT_MARKS_RE = re.compile(r"\((\d+)\s*marks?\)\s*$", re.IGNORECASE)
_MANUAL_NUMBERING_RE = re.compile(r"^\s*(?:\d+[.)]|[-•*])\s+")
_PAGE_TOKEN_RE = re.compile(r"^(\d+)(?:\s*[-–]\s*(\d+))?$")
NEAR_DUPLICATE_RATIO = 0.9


# --------------------------------------------------------------------------- results


@dataclass
class Issue:
    severity: str  # "error" | "warning"
    message: str
    record_id: str | None = None


@dataclass
class ConversionPaths:
    project_root: Path
    raw_root: Path  # data/raw
    records_dir: Path  # data/evaluation/records
    assets_root: Path  # data/assets
    reports_dir: Path  # reports/conversion


@dataclass
class _PendingAsset:
    asset: VisualAsset
    blob: bytes
    target: Path


@dataclass
class ConversionResult:
    paper_id: str | None
    records: list[EvalRecord] = field(default_factory=list)
    assets: list[_PendingAsset] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    ignored_preamble_blocks: int = 0
    written: bool = False
    report_path: Path | None = None

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]


# --------------------------------------------------------------------------- config


def load_dataset_config(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- helpers


def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


def _field_table(blocks: list[Block]) -> dict[str, str]:
    """Read two-column Field | Value tables into a dict with normalised keys."""
    values: dict[str, str] = {}
    for block in blocks:
        for row in block.rows or []:
            if len(row) < 2:
                continue
            key = re.sub(r"\s+", "_", row[0].strip().lower())
            if key in ("", "field"):
                continue
            values[key] = row[1].strip()
    return values


def _data_rows(blocks: list[Block], header_first_cell: str) -> list[list[str]]:
    """Rows of a header-led table, skipping the header row and fully empty rows."""
    rows: list[list[str]] = []
    for block in blocks:
        for row in block.rows or []:
            if not any(c.strip() for c in row):
                continue
            if row[0].strip().lower() == header_first_cell:
                continue
            rows.append(row)
    return rows


def _table_markdown(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)


def _section_text(blocks: list[Block]) -> str:
    parts: list[str] = []
    for block in blocks:
        if block.kind == "table" and block.rows:
            parts.append(_table_markdown(block.rows))
        elif block.text:
            parts.append(f"- {block.text}" if block.is_list else block.text)
    return "\n".join(parts).strip()


def parse_pages(text: str) -> list[int]:
    """Parse '12', '12, 14' or '12-14' into a sorted list of page numbers."""
    pages: set[int] = set()
    for token in re.split(r"[,;]", text):
        token = token.strip()
        if not token:
            continue
        m = _PAGE_TOKEN_RE.match(token)
        if not m:
            raise ValueError(f"invalid page specification '{token}'")
        start = int(m.group(1))
        end = int(m.group(2) or start)
        if start < 1 or end < start:
            raise ValueError(f"invalid page range '{token}'")
        pages.update(range(start, end + 1))
    if not pages:
        raise ValueError("no pages given")
    return sorted(pages)


def question_ids(heading: str) -> tuple[str, str | None, str]:
    """'QUESTION Q1(a)(ii)' -> ('Q1', 'a(ii)', 'Q1A-II')."""
    m = QUESTION_HEADING_RE.match(heading.strip())
    if not m:
        raise ValueError(f"invalid question heading '{heading}'")
    parent = f"Q{m.group(1)}"
    parts = _SUBPART_RE.findall(m.group(2))
    if not parts:
        return parent, None, parent
    sub = parts[0] + "".join(f"({p})" for p in parts[1:])
    suffix = parent + parts[0].upper() + "".join(f"-{p.upper()}" for p in parts[1:])
    return parent, sub, suffix


def _normalise_question(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


# --------------------------------------------------------------------------- structure


@dataclass
class _QuestionBlock:
    heading: str
    sections: dict[str, list[Block]] = field(default_factory=dict)
    stray: list[Block] = field(default_factory=list)


def _split_document(blocks: list[Block], result: ConversionResult):
    paper_blocks: list[Block] | None = None
    questions: list[_QuestionBlock] = []
    current_section: list[Block] | None = None

    for block in blocks:
        text = block.text.strip() if block.kind == "paragraph" else ""
        if text == PAPER_LABEL:
            paper_blocks = []
            current_section = paper_blocks
            continue
        if text.startswith("QUESTION ") and text not in SECTION_LABELS:
            questions.append(_QuestionBlock(heading=text))
            current_section = None
            continue
        if questions and text in SECTION_LABELS:
            current_section = questions[-1].sections.setdefault(text, [])
            continue
        if paper_blocks is None and not questions:
            if not block.is_empty:
                result.ignored_preamble_blocks += 1
            continue
        if current_section is None:
            if questions and not block.is_empty:
                questions[-1].stray.append(block)
            continue
        if block.kind == "paragraph" and block.style.startswith("Heading") and text:
            result.issues.append(
                Issue(
                    "warning", f"Unrecognised heading '{text}' (content kept in previous section)"
                )
            )
        current_section.append(block)
    return paper_blocks, questions


# --------------------------------------------------------------------------- converter


class DocxConverter:
    def __init__(self, dataset_config: dict, paths: ConversionPaths):
        self.config = dataset_config
        self.paths = paths

    # -- public -------------------------------------------------------------------------

    def convert(self, docx_path: Path, write: bool = True) -> ConversionResult:
        """Convert one DOCX. Outputs are written only if there are no errors."""
        blocks = read_docx(docx_path)
        result = ConversionResult(paper_id=None)
        paper_blocks, questions = _split_document(blocks, result)

        for block in blocks:
            for item in block.unsupported:
                result.issues.append(
                    Issue(
                        "warning",
                        f"Unsupported content not extracted: {item} (block {block.index})",
                    )
                )

        if paper_blocks is None:
            result.issues.append(Issue("error", f"Missing '{PAPER_LABEL}' section"))
            return self._finish(result, docx_path, write)
        exam_ctx = self._paper_metadata(paper_blocks, result)
        if exam_ctx is None:
            return self._finish(result, docx_path, write)
        if not questions:
            result.issues.append(Issue("error", "No 'QUESTION Qn(x)' blocks found"))

        for q in questions:
            self._build_record(q, exam_ctx, result)

        self._cross_record_checks(result)
        return self._finish(result, docx_path, write)

    # -- paper ---------------------------------------------------------------------------

    def _paper_metadata(self, blocks: list[Block], result: ConversionResult) -> dict | None:
        meta = _field_table(blocks)
        paper_id = meta.get("paper_id", "").strip()
        if not paper_id:
            result.issues.append(Issue("error", "PAPER METADATA: paper_id is empty"))
            return None
        result.paper_id = paper_id
        paper_cfg = self.config["papers"].get(paper_id)
        if paper_cfg is None:
            result.issues.append(
                Issue("error", f"paper_id '{paper_id}' is not in configs/evaluation_dataset.json")
            )
            return None

        subject_id = paper_cfg["subject_id"]
        subject_cfg = self.config["subjects"][subject_id]
        if meta.get("subject_id") and meta["subject_id"] != subject_id:
            result.issues.append(
                Issue("error", f"subject_id '{meta['subject_id']}' != config '{subject_id}'")
            )
        if meta.get("course_code") and meta["course_code"] != subject_cfg["course_code"]:
            result.issues.append(
                Issue(
                    "error",
                    f"course_code '{meta['course_code']}' != '{subject_cfg['course_code']}'",
                )
            )

        year: int | None = None
        if meta.get("year"):
            if re.fullmatch(r"\d{4}", meta["year"]):
                year = int(meta["year"])
            else:
                result.issues.append(Issue("error", f"year '{meta['year']}' is not a 4-digit year"))

        original_pdf = meta.get("original_pdf") or None
        if original_pdf:
            pdf_path = self.paths.raw_root / "past_year_papers" / subject_id / original_pdf
            if self.paths.raw_root.is_dir() and not pdf_path.is_file():
                result.issues.append(Issue("error", f"original_pdf does not resolve: {pdf_path}"))
        else:
            result.issues.append(Issue("warning", "original_pdf is empty"))

        return {
            "paper_id": paper_id,
            "subject_id": subject_id,
            "split": paper_cfg["split"],
            "exam": {
                "paper_id": paper_id,
                "year": year,
                "session": meta.get("session") or None,
                "course_code": meta.get("course_code") or None,
                "course_title": meta.get("course_title") or None,
                "exam_date": meta.get("exam_date") or None,
                "original_pdf": original_pdf,
            },
        }

    # -- record --------------------------------------------------------------------------

    def _build_record(self, q: _QuestionBlock, ctx: dict, result: ConversionResult) -> None:
        def err(msg: str) -> None:
            result.issues.append(Issue("error", msg, record_id))

        def warn(msg: str) -> None:
            result.issues.append(Issue("warning", msg, record_id))

        try:
            parent, sub, suffix = question_ids(q.heading)
        except ValueError as exc:
            result.issues.append(Issue("error", str(exc)))
            return
        record_id = f"{ctx['paper_id']}-{suffix}"
        sections = q.sections

        for label in SECTION_LABELS:
            if label not in sections and label not in OPTIONAL_LABELS:
                warn(f"Section '{label}' is missing")
        if q.stray:
            warn(f"{len(q.stray)} block(s) before the first section label were ignored")
        for label, blocks in sections.items():
            if label not in ("QUESTION ASSETS", "ANSWER ASSETS") and any(b.images for b in blocks):
                warn(f"Image(s) in '{label}' cannot be associated; move them to an ASSETS section")

        # metadata
        meta = _field_table(sections.get("QUESTION METADATA", []))
        marks = None
        if meta.get("marks"):
            m = _MARKS_RE.match(meta["marks"])
            if m:
                marks = int(m.group(1))
            else:
                err(f"marks '{meta['marks']}' is not a whole number (leave blank if unknown)")
        original_page = None
        if meta.get("original_page"):
            if meta["original_page"].isdigit() and int(meta["original_page"]) >= 1:
                original_page = int(meta["original_page"])
            else:
                err(f"original_page '{meta['original_page']}' is not a positive integer")
        question_type = None
        if meta.get("question_type"):
            question_type = re.sub(r"[\s-]+", "_", meta["question_type"].strip().lower())
            if question_type not in QUESTION_TYPES:
                err(f"question_type '{meta['question_type']}' not in {list(QUESTION_TYPES)}")
                question_type = None
        else:
            warn("question_type is empty")

        # text sections
        question_text = _section_text(sections.get("QUESTION TEXT", []))
        if not question_text:
            err("QUESTION TEXT is empty")
        parent_context_raw = _section_text(sections.get("PARENT CONTEXT", []))
        parent_context = None if parent_context_raw.lower() in ("", "none") else parent_context_raw
        figure_text = _section_text(sections.get("QUESTION FIGURE TEXT", [])) or None
        if figure_text is None and any(b.images for b in sections.get("QUESTION ASSETS", [])):
            warn(
                "QUESTION ASSETS has image(s) but QUESTION FIGURE TEXT is empty; the answer model "
                "is text-only, so type what the figure shows if the question depends on it"
            )
        if sub is not None and not parent_context_raw:
            warn("PARENT CONTEXT is empty; write 'none' if the subquestion needs no parent context")

        # verification
        ver = _field_table(sections.get("VERIFICATION", []))
        status = (ver.get("status") or "").strip().lower()
        if not status:
            warn("verification status is empty; treated as 'draft'")
            status = "draft"
        elif status not in VERIFICATION_STATUSES:
            err(f"verification status '{status}' not in {list(VERIFICATION_STATUSES)}")
            status = "draft"
        review_date = None
        if ver.get("date"):
            try:
                review_date = date.fromisoformat(ver["date"])
            except ValueError:
                err(f"verification date '{ver['date']}' is not YYYY-MM-DD")

        # answer
        answer_blocks = sections.get("REFERENCE ANSWER", [])
        answer_text = _section_text(answer_blocks)
        reference_answer = None
        if answer_text:
            content_blocks = []
            for b in answer_blocks:
                if b.kind == "table" and b.rows:
                    content_blocks.append({"type": "table", "rows": b.rows})
                elif b.text:
                    kind = "list_item" if b.is_list else "paragraph"
                    content_blocks.append({"type": kind, "text": b.text})
            reference_answer = {"text": answer_text, "content_blocks": content_blocks}
        elif status != "insufficient_evidence":
            warn("REFERENCE ANSWER is empty")

        # key points
        key_points = []
        for b in sections.get("KEY POINTS", []):
            text = _MANUAL_NUMBERING_RE.sub("", b.text).strip()
            if not text:
                continue
            m = _KEY_POINT_MARKS_RE.search(text)
            kp_marks = int(m.group(1)) if m else None
            if m:
                text = text[: m.start()].strip()
            key_points.append({"point": text, "marks": kp_marks})

        # relevant locations
        relevant = []
        for row in _data_rows(sections.get("RELEVANT LOCATIONS", []), "source_id"):
            cells = (row + ["", "", ""])[:3]
            source_id = self._resolve_source(cells[0], ctx["subject_id"], err, warn)
            try:
                pages = parse_pages(cells[1])
            except ValueError as exc:
                err(f"RELEVANT LOCATIONS '{cells[0]}': {exc}")
                continue
            if cells[2].strip() not in ("1", "2"):
                err(f"RELEVANT LOCATIONS '{cells[0]}': relevance must be 1 or 2")
                continue
            if source_id:
                relevant.append(
                    {"source_id": source_id[0], "pages": pages, "relevance": int(cells[2])}
                )
        if not relevant and status != "insufficient_evidence":
            warn("No RELEVANT LOCATIONS (needed for retrieval evaluation)")

        # evidence
        evidence = []
        for row in _data_rows(sections.get("EVIDENCE REFERENCES", []), "source_id"):
            cells = (row + ["", "", "", ""])[:4]
            source = self._resolve_source(cells[0], ctx["subject_id"], err, warn)
            if not cells[1].strip():
                err(f"EVIDENCE REFERENCES '{cells[0]}': page_or_slide is empty")
                continue
            supporting = []
            for token in filter(None, (t.strip() for t in re.split(r"[,;]", cells[3]))):
                if not token.isdigit() or not 1 <= int(token) <= len(key_points):
                    err(f"EVIDENCE REFERENCES '{cells[0]}': key point '{token}' does not exist")
                    continue
                supporting.append(key_points[int(token) - 1]["point"])
            if not cells[3].strip():
                warn(f"EVIDENCE REFERENCES '{cells[0]}': no supported key points listed")
            if source:
                evidence.append(
                    {
                        "source_id": source[0],
                        "filename": source[1],
                        "page_or_slide": cells[1].strip(),
                        "section": cells[2].strip() or None,
                        "supporting_points": supporting,
                    }
                )

        # assets
        asset_ids = []
        for label, role, code, folder in (
            ("QUESTION ASSETS", "question_image", "QIMG", "question_images"),
            ("ANSWER ASSETS", "answer_image", "AIMG", "answer_images"),
        ):
            asset_ids += self._collect_assets(
                sections.get(label, []), record_id, role, code, folder, ctx, original_page, result
            )

        record_data = {
            "record_id": record_id,
            "subject_id": ctx["subject_id"],
            "exam": {**ctx["exam"], "original_pages": [original_page] if original_page else []},
            "question": {
                "parent_number": parent,
                "subquestion_number": sub,
                "parent_context": parent_context,
                "figure_text": figure_text,
                # Placeholder only so the record can appear in the report; the
                # "QUESTION TEXT is empty" error above blocks any output.
                "text": question_text or "(missing)",
                "marks": marks,
                "original_page": original_page,
            },
            "question_type": question_type,
            "relevant_locations": relevant,
            "reference_answer": reference_answer,
            "key_points": key_points,
            "evidence": evidence,
            "visual_assets": asset_ids,
            "verification": {
                "status": status,
                "reviewer": ver.get("reviewer") or None,
                "date": review_date,
                "notes": ver.get("notes") or None,
            },
            "dataset_split": ctx["split"],
        }
        try:
            record = EvalRecord.model_validate(record_data)
        except ValidationError as exc:
            for e in exc.errors():
                loc = ".".join(str(p) for p in e["loc"])
                err(f"schema: {loc + ': ' if loc else ''}{e['msg']}")
            return
        # Records with errors are kept so the report lists them; nothing is written on errors.
        result.records.append(record)

    def _resolve_source(
        self, raw: str, subject_id: str, err, warn
    ) -> tuple[str, str | None] | None:
        """Accept 'os_notes_04', 'os_notes_04.pptx' or 'operating_systems:os_notes_04'."""
        text = raw.strip()
        if not text:
            err("source_id is empty")
            return None
        subject = subject_id
        if ":" in text:
            subject, text = (s.strip() for s in text.split(":", 1))
        stem = Path(text).stem
        if subject not in self.config["subjects"]:
            err(f"source '{raw}': unknown subject '{subject}'")
            return None
        if subject != subject_id:
            warn(f"source '{raw}' belongs to another subject ({subject})")
        source_id = f"{subject}:{stem}"
        notes_dir = self.paths.raw_root / "lecture_notes" / subject
        if not notes_dir.is_dir():
            warn(f"lecture notes folder not found, cannot verify '{source_id}'")
            return source_id, None
        for ext in (".pdf", ".pptx"):
            if (notes_dir / f"{stem}{ext}").is_file():
                return source_id, f"{stem}{ext}"
        err(f"source '{raw}' does not resolve to a lecture-note file in {notes_dir}")
        return None

    def _collect_assets(
        self, blocks, record_id, role, code, folder, ctx, page, result
    ) -> list[str]:
        ids: list[str] = []
        last: _PendingAsset | None = None
        for block in blocks:
            for image in block.images:
                asset_id = f"{record_id}-{code}-{len(ids) + 1:02d}"
                target = self.paths.assets_root / folder / f"{asset_id}.{image.ext}"
                asset = VisualAsset(
                    asset_id=asset_id,
                    record_id=record_id,
                    role=role,
                    path=target.relative_to(self.paths.project_root).as_posix(),
                    source=(
                        f"{ctx['exam']['original_pdf']} p.{page}"
                        if role == "question_image" and ctx["exam"]["original_pdf"] and page
                        else None
                    ),
                    sha256=hashlib.sha256(image.blob).hexdigest(),
                )
                last = _PendingAsset(asset, image.blob, target)
                result.assets.append(last)
                ids.append(asset_id)
            if block.text and not block.images:
                if last is not None and last.asset.caption is None:
                    last.asset.caption = block.text
                else:
                    result.issues.append(
                        Issue("warning", f"Text in {role} section not used as a caption", record_id)
                    )
        for pending in result.assets:
            if pending.asset.record_id == record_id and pending.asset.caption is None:
                result.issues.append(
                    Issue("warning", f"{pending.asset.asset_id} has no caption", record_id)
                )
        return ids

    # -- cross-record --------------------------------------------------------------------

    def _cross_record_checks(self, result: ConversionResult) -> None:
        seen: set[str] = set()
        for r in result.records:
            if r.record_id in seen:
                result.issues.append(Issue("error", "Duplicate record_id", r.record_id))
            seen.add(r.record_id)

        def near_dups(a_list, b_list, same_file):
            for i, a in enumerate(a_list):
                for j, b in enumerate(b_list):
                    if same_file and j <= i:
                        continue
                    ta, tb = (
                        _normalise_question(a.question.text),
                        _normalise_question(b.question.text),
                    )
                    if ta and tb:
                        ratio = difflib.SequenceMatcher(None, ta, tb).ratio()
                        if ratio >= NEAR_DUPLICATE_RATIO:
                            yield a, b, ratio

        for a, b, ratio in near_dups(result.records, result.records, True):
            result.issues.append(
                Issue(
                    "warning",
                    f"Near-duplicate of {b.record_id} (similarity {ratio:.2f})",
                    a.record_id,
                )
            )

        others = []
        if self.paths.records_dir.is_dir():
            for path in sorted(self.paths.records_dir.glob("*.jsonl")):
                if path.name.endswith(".assets.jsonl") or path.stem == result.paper_id:
                    continue
                with path.open(encoding="utf-8") as fh:
                    others += [EvalRecord.model_validate_json(line) for line in fh if line.strip()]
        for a, b, ratio in near_dups(result.records, others, False):
            note = (
                " ACTION REQUIRED: different splits; near-duplicates must share a split"
                if a.dataset_split != b.dataset_split
                else ""
            )
            result.issues.append(
                Issue(
                    "warning",
                    f"Near-duplicate of {b.record_id} in another paper "
                    f"(similarity {ratio:.2f}).{note}",
                    a.record_id,
                )
            )

    # -- output --------------------------------------------------------------------------

    def _finish(self, result: ConversionResult, docx_path: Path, write: bool) -> ConversionResult:
        if write and result.paper_id and not result.errors:
            self._write_outputs(result)
            result.written = True
        if write:
            result.report_path = self._write_report(result, docx_path)
        return result

    def _write_outputs(self, result: ConversionResult) -> None:
        paper_id = result.paper_id
        new_assets = {p.target for p in result.assets}
        for folder in ("question_images", "answer_images"):
            folder_path = self.paths.assets_root / folder
            if folder_path.is_dir():
                for stale in folder_path.glob(f"{paper_id}-*"):
                    if stale not in new_assets:
                        result.issues.append(
                            Issue(
                                "warning", f"Stale asset from an earlier run (not deleted): {stale}"
                            )
                        )

        self.paths.records_dir.mkdir(parents=True, exist_ok=True)
        records_path = self.paths.records_dir / f"{paper_id}.jsonl"
        with records_path.open("w", encoding="utf-8", newline="\n") as fh:
            for r in result.records:
                fh.write(json.dumps(r.model_dump(mode="json"), ensure_ascii=False) + "\n")
        manifest_path = self.paths.records_dir / f"{paper_id}.assets.jsonl"
        with manifest_path.open("w", encoding="utf-8", newline="\n") as fh:
            for p in result.assets:
                fh.write(json.dumps(p.asset.model_dump(mode="json"), ensure_ascii=False) + "\n")
        for p in result.assets:
            p.target.parent.mkdir(parents=True, exist_ok=True)
            p.target.write_bytes(p.blob)

    def _write_report(self, result: ConversionResult, docx_path: Path) -> Path:
        name = result.paper_id or docx_path.stem
        self.paths.reports_dir.mkdir(parents=True, exist_ok=True)
        path = self.paths.reports_dir / f"{name}.md"
        statuses: dict[str, int] = {}
        for r in result.records:
            statuses[r.verification.status] = statuses.get(r.verification.status, 0) + 1
        lines = [
            f"# Conversion report: {name}",
            "",
            f"- Source: `{docx_path.name}`",
            f"- Result: **{'WRITTEN' if result.written else 'NOT WRITTEN'}**"
            f" ({len(result.errors)} errors, {len(result.warnings)} warnings)",
            f"- Records: {len(result.records)} · Assets: {len(result.assets)}"
            f" · Status counts: {statuses or '{}'}",
            f"- Preamble blocks ignored: {result.ignored_preamble_blocks}",
            "",
            "> A technically successful conversion does not mean the academic content is",
            "> correct or approved. Only human review sets `verified`.",
            "",
            "## Records",
            "",
            "| record_id | split | status | type | marks | locations | key points | assets |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for r in result.records:
            marks = "" if r.question.marks is None else r.question.marks
            lines.append(
                f"| {r.record_id} | {r.dataset_split} | {r.verification.status} | "
                f"{r.question_type or ''} | {marks} | "
                f"{len(r.relevant_locations)} | {len(r.key_points)} | {len(r.visual_assets)} |"
            )
        for title, items in (("Errors", result.errors), ("Warnings", result.warnings)):
            lines += ["", f"## {title}", ""]
            lines += [f"- [{i.record_id or 'paper'}] {i.message}" for i in items] or ["- none"]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        return path
