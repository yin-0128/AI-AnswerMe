"""Untrusted-input checks for source files (threat model T1-T4).

Nothing here parses document content; it only decides whether a file is safe to hand to a parser.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path


class UnsafeFileError(Exception):
    """The file must not be parsed."""


_DRIVE = re.compile(r"^[A-Za-z]:")


def _unsafe_entry_name(name: str) -> bool:
    """An entry that would escape the container if extracted by name (threat model T3):
    absolute, drive-qualified, or with a ``..`` segment (either slash direction)."""
    norm = name.replace("\\", "/")
    return norm.startswith("/") or bool(_DRIVE.match(norm)) or ".." in norm.split("/")


def check_zip_container(
    path: Path,
    required_member: str,
    max_entries: int,
    max_uncompressed_bytes: int,
) -> set[str]:
    """Validate an Office (ZIP) container without extracting it. Returns member names."""
    if not zipfile.is_zipfile(path):
        raise UnsafeFileError("not a valid ZIP-based Office file")
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        if len(infos) > max_entries:
            raise UnsafeFileError(f"too many ZIP entries ({len(infos)} > {max_entries})")
        total = sum(i.file_size for i in infos)
        if total > max_uncompressed_bytes:
            raise UnsafeFileError(f"uncompressed size {total} exceeds limit (possible ZIP bomb)")
        names = {i.filename for i in infos}
        bad = sorted(n for n in names if _unsafe_entry_name(n))
        if bad:
            raise UnsafeFileError(f"unsafe ZIP entry name(s) {bad[:3]} (path traversal)")
    if required_member not in names:
        raise UnsafeFileError(f"missing {required_member}; not the expected document type")
    if any(n.lower().endswith("vbaproject.bin") for n in names):
        raise UnsafeFileError("contains macros (vbaProject.bin); macro files are rejected")
    return names


def validate_source_file(path: Path, limits: dict) -> str:
    """Check extension, signature and size limits. Returns the file format ('pdf' | 'pptx')."""
    suffix = path.suffix.lower()
    if suffix not in (".pdf", ".pptx"):
        raise UnsafeFileError(f"unsupported file type '{suffix}' (only .pdf and .pptx)")
    if path.is_symlink():
        raise UnsafeFileError("symbolic links are not followed")
    size = path.stat().st_size
    if size == 0:
        raise UnsafeFileError("file is empty")
    if size > limits["max_file_bytes"]:
        raise UnsafeFileError(f"file size {size} exceeds {limits['max_file_bytes']} bytes")
    with path.open("rb") as fh:
        head = fh.read(8)
    if suffix == ".pdf":
        if not head.startswith(b"%PDF-"):
            raise UnsafeFileError("extension is .pdf but content is not a PDF")
        return "pdf"
    if not head.startswith(b"PK"):
        raise UnsafeFileError("extension is .pptx but content is not a ZIP container")
    check_zip_container(
        path,
        "ppt/presentation.xml",
        limits["max_zip_entries"],
        limits["max_uncompressed_bytes"],
    )
    return "pptx"
