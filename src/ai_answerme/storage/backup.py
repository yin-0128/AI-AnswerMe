"""Timestamped, verified ZIP backups of private project data.

Private course materials and evaluation data are excluded from Git (ADR-0003),
so they need a separate backup. Each archive contains a ``MANIFEST.json`` with
the SHA-256 of every file so a restore can be verified.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime
from pathlib import Path

# reports/: scored runs and the owner's calibration scores cannot be regenerated.
# data/chats and data/traces: the student's saved chats and answer ratings.
DEFAULT_INCLUDE = (
    "data/raw",
    "data/evaluation",
    "data/assets",
    "data/chats",
    "data/traces",
    "reports",
)
BACKUP_PREFIX = "ai-answerme-data-"


class BackupError(Exception):
    """Raised when a backup cannot be created safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def create_backup(
    project_root: Path,
    dest_dir: Path,
    include: tuple[str, ...] = DEFAULT_INCLUDE,
    keep: int = 5,
    now: datetime | None = None,
) -> Path:
    """Create a verified ZIP backup of ``include`` folders in ``dest_dir``.

    Keeps the newest ``keep`` backups in ``dest_dir`` and deletes older ones
    (only files matching this tool's own naming pattern). Returns the archive path.
    """
    project_root = project_root.resolve()
    dest_dir = dest_dir.resolve()
    if keep < 1:
        raise BackupError("keep must be at least 1")
    if dest_dir == project_root or project_root in dest_dir.parents:
        raise BackupError(f"Backup destination must be outside the project: {dest_dir}")

    files = sorted(
        p
        for folder in include
        if (project_root / folder).is_dir()
        for p in (project_root / folder).rglob("*")
        if p.is_file()
    )
    if not files:
        raise BackupError(f"No files found under {include} in {project_root}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    archive = dest_dir / f"{BACKUP_PREFIX}{stamp}.zip"
    if archive.exists():
        raise BackupError(f"Backup already exists: {archive}")

    manifest = {"created": stamp, "include": list(include), "files": {}}
    tmp = archive.with_suffix(".zip.partial")
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in files:
                rel = path.relative_to(project_root).as_posix()
                zf.write(path, rel)
                manifest["files"][rel] = _sha256(path)
            zf.writestr("MANIFEST.json", json.dumps(manifest, indent=2))
        with zipfile.ZipFile(tmp) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise BackupError(f"Archive verification failed at {bad}")
        tmp.replace(archive)
    finally:
        tmp.unlink(missing_ok=True)

    old = sorted(dest_dir.glob(f"{BACKUP_PREFIX}*.zip"))[:-keep]
    for stale in old:
        stale.unlink()
    return archive
