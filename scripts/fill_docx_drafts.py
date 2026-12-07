"""Write draft reference answers into a COPY of an authoring DOCX for human review.

    python scripts/fill_docx_drafts.py data/evaluation/authoring/drafts/drafts.json

The drafts file maps paper_id -> {"QUESTION Q1(a)": {...}} (format: see
src/ai_answerme/evaluation/docx_drafts.py). For each paper it reads
data/evaluation/authoring/<paper_id>.docx (never modified) and writes
data/evaluation/authoring/drafts/<paper_id>.draft.docx. Only empty sections are filled and
the verification status is never changed. Validate the copy with
``python scripts/convert_docx_to_jsonl.py <copy> --check``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.evaluation.docx_drafts import fill_drafts  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("drafts", type=Path)
    parser.add_argument("--overwrite", action="store_true", help="Replace existing draft copies")
    args = parser.parse_args()

    authoring = PROJECT_ROOT / "data/evaluation/authoring"
    papers = json.loads(args.drafts.read_text(encoding="utf-8"))
    for paper_id, drafts in papers.items():
        out = authoring / "drafts" / f"{paper_id}.draft.docx"
        report = fill_drafts(authoring / f"{paper_id}.docx", out, drafts, args.overwrite)
        print(f"{paper_id} -> {out.relative_to(PROJECT_ROOT)}")
        if report.added:
            print(f"  new question blocks: {', '.join(report.added)}")
        for q in drafts:
            kept = report.skipped[q]
            skipped = f"  (kept owner's content: {', '.join(kept)})" if kept else ""
            print(f"  {q}: filled {', '.join(report.filled[q]) or '-'}{skipped}")
        if report.questions_without_draft:
            print(f"  no draft for: {', '.join(report.questions_without_draft)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
