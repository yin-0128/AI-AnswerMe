"""Assemble converted per-paper records into a versioned evaluation dataset.

Inputs:  data/evaluation/records/<paper_id>.jsonl (+ .assets.jsonl), produced by the converter.
Outputs: data/evaluation/datasets/eval-all-v<version>.jsonl
         data/evaluation/datasets/eval-all-v<version>.assets.jsonl
         data/evaluation/datasets/eval-all-v<version>.manifest.json
         data/evaluation/CHANGELOG.md (entry appended)

Versions are immutable: an existing version is never overwritten (dataset-governance.md §6).
Records listed in the config's ``exclusions`` ({record_id: reason}, owner-approved) are left
out of the dataset and recorded with their reason in the manifest and changelog.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from ai_answerme.domain.evaluation import EvalRecord, VisualAsset

VERSION_RE = re.compile(r"^\d+\.\d+$")
DATASET_NAME = "eval-all"


class DatasetBuildError(Exception):
    """The dataset cannot be built; ``problems`` lists every reason."""

    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class BuildResult:
    version: str
    dataset_path: Path
    records: list[EvalRecord]
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    excluded: dict[str, str] = field(default_factory=dict)  # record_id -> reason
    previous_version: str | None = None


def _canonical(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _version_key(version: str) -> tuple[int, int]:
    major, minor = version.split(".")
    return int(major), int(minor)


def _existing_versions(datasets_dir: Path) -> list[str]:
    versions = []
    for path in datasets_dir.glob(f"{DATASET_NAME}-v*.jsonl"):
        m = re.fullmatch(rf"{DATASET_NAME}-v(\d+\.\d+)", path.stem)
        if m:
            versions.append(m.group(1))
    return sorted(versions, key=_version_key)


def _load_jsonl(path: Path, model, problems: list[str]) -> list:
    items = []
    with path.open(encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                items.append(model.model_validate_json(line))
            except ValidationError as exc:
                problems.append(f"{path.name}:{line_no}: invalid record: {exc.errors()[0]['msg']}")
    return items


def build_dataset(
    project_root: Path,
    records_dir: Path,
    datasets_dir: Path,
    changelog_path: Path,
    config: dict,
    version: str,
    note: str,
    today: date | None = None,
) -> BuildResult:
    """Validate all converted records and write an immutable dataset version."""
    problems: list[str] = []
    if not VERSION_RE.match(version):
        raise DatasetBuildError([f"version '{version}' must look like MAJOR.MINOR, e.g. 0.1"])
    if not note.strip():
        raise DatasetBuildError(["a change note is required (why this version exists)"])
    existing = _existing_versions(datasets_dir) if datasets_dir.is_dir() else []
    if version in existing:
        raise DatasetBuildError([f"version {version} already exists; versions are immutable"])
    if existing and _version_key(version) <= _version_key(existing[-1]):
        raise DatasetBuildError([f"version {version} must be newer than {existing[-1]}"])

    record_files = sorted(
        p for p in records_dir.glob("*.jsonl") if not p.name.endswith(".assets.jsonl")
    )
    if not record_files:
        raise DatasetBuildError([f"no converted record files in {records_dir}"])

    records: list[EvalRecord] = []
    assets: list[VisualAsset] = []
    sources = {}
    for path in record_files:
        records += _load_jsonl(path, EvalRecord, problems)
        sources[path.name] = _sha256_file(path)
        asset_path = path.with_name(f"{path.stem}.assets.jsonl")
        if asset_path.is_file():
            assets += _load_jsonl(asset_path, VisualAsset, problems)
            sources[asset_path.name] = _sha256_file(asset_path)

    # Identity and split integrity
    for rid, count in Counter(r.record_id for r in records).items():
        if count > 1:
            problems.append(f"duplicate record_id {rid}")
    for r in records:
        paper = config["papers"].get(r.exam.paper_id)
        if paper is None:
            problems.append(f"{r.record_id}: paper {r.exam.paper_id} not in config")
            continue
        if r.dataset_split != paper["split"]:
            problems.append(
                f"{r.record_id}: split '{r.dataset_split}' != approved '{paper['split']}'"
            )
        if r.subject_id != paper["subject_id"]:
            problems.append(f"{r.record_id}: subject '{r.subject_id}' != '{paper['subject_id']}'")

    # Asset integrity
    assets_by_id = {a.asset_id: a for a in assets}
    for a in assets:
        file = project_root / a.path
        if not file.is_file():
            problems.append(f"asset {a.asset_id}: file missing ({a.path})")
        elif _sha256_file(file) != a.sha256:
            problems.append(f"asset {a.asset_id}: file changed since conversion (hash mismatch)")
    for r in records:
        for asset_id in r.visual_assets:
            if asset_id not in assets_by_id:
                problems.append(f"{r.record_id}: asset {asset_id} not in any asset manifest")

    # Owner-approved exclusions (e.g. exact repeats across splits): must name real records
    exclusions: dict[str, str] = config.get("exclusions", {})
    known = {r.record_id for r in records}
    for rid, reason in exclusions.items():
        if rid not in known:
            problems.append(f"exclusion {rid} is not a converted record")
        if not str(reason).strip():
            problems.append(f"exclusion {rid} needs a reason")

    if problems:
        raise DatasetBuildError(problems)

    dropped_assets = {a for r in records if r.record_id in exclusions for a in r.visual_assets}
    records = [r for r in records if r.record_id not in exclusions]
    assets = [a for a in assets if a.asset_id not in dropped_assets]
    records.sort(key=lambda r: r.record_id)
    assets.sort(key=lambda a: a.asset_id)
    record_dicts = {r.record_id: r.model_dump(mode="json") for r in records}

    # Diff against the previous version
    result = BuildResult(
        version=version,
        dataset_path=Path(),
        records=records,
        excluded=dict(sorted(exclusions.items())),
    )
    if existing:
        result.previous_version = existing[-1]
        prev_path = datasets_dir / f"{DATASET_NAME}-v{existing[-1]}.jsonl"
        with prev_path.open(encoding="utf-8") as fh:
            previous = {d["record_id"]: d for d in (json.loads(x) for x in fh if x.strip())}
        result.added = sorted(set(record_dicts) - set(previous))
        result.removed = sorted(set(previous) - set(record_dicts))
        result.changed = sorted(
            rid
            for rid in set(record_dicts) & set(previous)
            if _canonical(record_dicts[rid]) != _canonical(previous[rid])
        )
        if not (result.added or result.removed or result.changed):
            raise DatasetBuildError([f"no changes since version {existing[-1]}"])
    else:
        result.added = sorted(record_dicts)

    # Write outputs
    datasets_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{DATASET_NAME}-v{version}"
    dataset_path = datasets_dir / f"{stem}.jsonl"
    with dataset_path.open("w", encoding="utf-8", newline="\n") as fh:
        for rid in sorted(record_dicts):
            fh.write(json.dumps(record_dicts[rid], ensure_ascii=False) + "\n")
    assets_path = datasets_dir / f"{stem}.assets.jsonl"
    with assets_path.open("w", encoding="utf-8", newline="\n") as fh:
        for a in assets:
            fh.write(json.dumps(a.model_dump(mode="json"), ensure_ascii=False) + "\n")

    built = (today or date.today()).isoformat()
    counts = {
        "records": len(records),
        "assets": len(assets),
        "by_subject": dict(sorted(Counter(r.subject_id for r in records).items())),
        "by_split": dict(sorted(Counter(r.dataset_split for r in records).items())),
        "by_status": dict(sorted(Counter(r.verification.status for r in records).items())),
        "with_relevant_locations": sum(1 for r in records if r.relevant_locations),
        "with_reference_answer": sum(1 for r in records if r.reference_answer),
    }
    manifest = {
        "dataset": DATASET_NAME,
        "version": version,
        "built": built,
        "schema_version": records[0].schema_version,
        "config_version": config.get("config_version"),
        "previous_version": result.previous_version,
        "note": note.strip(),
        "counts": counts,
        "excluded": result.excluded,
        "sha256": {
            dataset_path.name: _sha256_file(dataset_path),
            assets_path.name: _sha256_file(assets_path),
        },
        "source_files": sources,
    }
    (datasets_dir / f"{stem}.manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )

    def _ids(ids: list[str]) -> str:
        return ", ".join(ids) if ids else "none"

    entry = [
        f"## v{version} — {built}",
        "",
        f"- **Note:** {note.strip()}",
        f"- **Previous:** {('v' + result.previous_version) if result.previous_version else 'none'}",
        f"- **Counts:** {counts['records']} records ({counts['by_subject']}); "
        f"splits {counts['by_split']}; status {counts['by_status']}",
        f"- **Added ({len(result.added)}):** {_ids(result.added)}",
        f"- **Changed ({len(result.changed)}):** {_ids(result.changed)}",
        f"- **Removed ({len(result.removed)}):** {_ids(result.removed)}",
        f"- **Excluded ({len(result.excluded)}):** "
        + (", ".join(f"{k} ({v})" for k, v in result.excluded.items()) or "none"),
        "",
    ]
    header = "# Evaluation Dataset Changelog\n\n"
    old = changelog_path.read_text(encoding="utf-8") if changelog_path.is_file() else header
    if not old.startswith(header):
        old = header + old
    changelog_path.parent.mkdir(parents=True, exist_ok=True)
    changelog_path.write_text(
        header + "\n".join(entry) + "\n" + old[len(header) :], encoding="utf-8", newline="\n"
    )

    result.dataset_path = dataset_path
    return result


def latest_dataset(datasets_dir: Path) -> Path:
    """Highest-versioned eval-all-v<major>.<minor>.jsonl in ``datasets_dir``."""
    found = []
    for p in datasets_dir.glob("eval-all-v*.jsonl"):
        m = re.fullmatch(r"eval-all-v(\d+)\.(\d+)\.jsonl", p.name)
        if m:
            found.append(((int(m[1]), int(m[2])), p))
    if not found:
        raise FileNotFoundError(f"no eval-all-v*.jsonl in {datasets_dir}")
    return max(found)[1]
