"""Back up private project data (data/raw, data/evaluation, data/assets) and reports/ to a ZIP.

Usage:
    python scripts/backup_data.py --dest "C:/Users/<you>/OneDrive/AI-AnswerMe-backups"
    python scripts/backup_data.py            # uses BACKUP_DIR from the environment
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.storage.backup import BackupError, create_backup  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dest", default=os.environ.get("BACKUP_DIR"), help="Backup folder")
    parser.add_argument("--keep", type=int, default=5, help="Number of backups to keep")
    args = parser.parse_args()
    if not args.dest:
        parser.error("Give --dest or set BACKUP_DIR")
    try:
        archive = create_backup(PROJECT_ROOT, Path(args.dest), keep=args.keep)
    except BackupError as exc:
        print(f"Backup failed: {exc}", file=sys.stderr)
        return 1
    print(f"Backup written: {archive} ({archive.stat().st_size / 1_048_576:.1f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
