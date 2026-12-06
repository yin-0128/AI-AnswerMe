"""Restart KEY POINTS numbering at 1 per question in existing authoring DOCX files.

    python scripts/fix_key_point_numbering.py data/evaluation/authoring/drafts/*.draft.docx

Only numbering properties change (text is never touched). Each file is first copied to
data/evaluation/authoring/backups/<name>.<timestamp>.docx. Close the file in Word first.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from docx import Document  # noqa: E402

from ai_answerme.evaluation.docx_numbering import restart_key_point_numbering  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()

    backups = PROJECT_ROOT / "data/evaluation/authoring/backups"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    status = 0
    for path in args.files:
        if (path.parent / f"~${path.name[2:]}").exists() or (
            path.parent / f"~${path.name}"
        ).exists():
            print(f"{path}: open in Word (lock file present); close it and re-run")
            status = 1
            continue
        document = Document(str(path))
        texts = [p.text for p in document.paragraphs]
        count = restart_key_point_numbering(document)
        if count == 0:
            print(f"{path}: already numbered per question; unchanged")
            continue
        assert [p.text for p in document.paragraphs] == texts
        backups.mkdir(parents=True, exist_ok=True)
        backup = backups / f"{path.stem}.{stamp}{path.suffix}"
        shutil.copy2(path, backup)
        document.save(str(path))
        print(f"{path}: restarted {count} key-point lists (backup: {backup.name})")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
