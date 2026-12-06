"""Create a Word authoring document for one exam paper (or a blank template).

Examples:
    python scripts/make_docx_template.py --paper UCCD2103_MAY2024 --questions "Q1(a),Q1(b),Q2(a)"
    python scripts/make_docx_template.py --blank --out docs/data/templates/eval-paper-template.docx

Default output: data/evaluation/authoring/<paper_id>.docx (private, not in Git).
Existing files are never overwritten.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.evaluation.docx_converter import load_dataset_config  # noqa: E402
from ai_answerme.evaluation.docx_template import build_template  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--paper", help="paper_id from configs/evaluation_dataset.json")
    group.add_argument("--blank", action="store_true", help="metadata left empty")
    parser.add_argument("--questions", default="Q1(a)", help='Comma-separated, e.g. "Q1(a),Q1(b)"')
    parser.add_argument("--out", type=Path, help="Output .docx path")
    parser.add_argument(
        "--config", type=Path, default=PROJECT_ROOT / "configs/evaluation_dataset.json"
    )
    args = parser.parse_args()

    out = args.out or PROJECT_ROOT / "data/evaluation/authoring" / f"{args.paper}.docx"
    if out.exists():
        print(f"Refusing to overwrite existing file: {out}", file=sys.stderr)
        return 1
    questions = [q.strip() for q in args.questions.split(",") if q.strip()]
    try:
        build_template(out, load_dataset_config(args.config), args.paper, questions)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Template written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
