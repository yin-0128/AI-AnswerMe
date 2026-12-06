"""Convert authored Word documents into eval-record/0.1 JSONL plus assets and a report.

Examples:
    python scripts/convert_docx_to_jsonl.py data/evaluation/authoring/UCCD2103_MAY2024.docx
    python scripts/convert_docx_to_jsonl.py data/evaluation/authoring/*.docx --check

Outputs (only when a file has no errors):
    data/evaluation/records/<paper_id>.jsonl           records
    data/evaluation/records/<paper_id>.assets.jsonl    asset manifest
    data/assets/{question,answer}_images/<asset_id>.*  images
Always: reports/conversion/<paper_id>.md               validation report
Exit code 1 if any file has errors.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.evaluation.docx_converter import (  # noqa: E402
    ConversionPaths,
    DocxConverter,
    load_dataset_config,
)
from ai_answerme.evaluation.docx_reader import DocxInputError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("docx", nargs="+", type=Path)
    parser.add_argument("--check", action="store_true", help="Validate only; write nothing")
    parser.add_argument(
        "--config", type=Path, default=PROJECT_ROOT / "configs/evaluation_dataset.json"
    )
    args = parser.parse_args()

    paths = ConversionPaths(
        project_root=PROJECT_ROOT,
        raw_root=PROJECT_ROOT / "data/raw",
        records_dir=PROJECT_ROOT / "data/evaluation/records",
        assets_root=PROJECT_ROOT / "data/assets",
        reports_dir=PROJECT_ROOT / "reports/conversion",
    )
    converter = DocxConverter(load_dataset_config(args.config), paths)
    failed = False
    for path in args.docx:
        if path.name.startswith("~$"):
            continue  # Word lock file
        try:
            result = converter.convert(path, write=not args.check)
        except DocxInputError as exc:
            print(f"{path.name}: REJECTED: {exc}")
            failed = True
            continue
        state = "OK" if not result.errors else "ERRORS"
        print(
            f"{path.name}: {state}: {len(result.records)} records, {len(result.assets)} assets, "
            f"{len(result.errors)} errors, {len(result.warnings)} warnings"
            + (f" -> {result.report_path}" if result.report_path else "")
        )
        if args.check:
            for issue in result.issues:
                print(f"  {issue.severity.upper()} [{issue.record_id or 'paper'}] {issue.message}")
        failed |= bool(result.errors)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
