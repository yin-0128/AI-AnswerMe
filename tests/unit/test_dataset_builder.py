import json
from datetime import date

import pytest

from ai_answerme.evaluation.dataset_builder import DatasetBuildError, build_dataset

from .conftest import CONFIG, PAPER, build_doc, good_question, png_bytes


@pytest.fixture
def converted(tmp_path, converter, project):
    """Two real converted papers in the synthetic project."""
    q = good_question()
    q["question_images"] = [(png_bytes(), "Figure 1")]
    assert converter.convert(build_doc(tmp_path / "a.docx", PAPER, [q])).written
    paper2 = {**PAPER, "paper_id": "UCCD2103_MAY2025", "original_pdf": ""}
    q2 = good_question("QUESTION Q2(a)", "Describe the purpose of a page table in paging.")
    assert converter.convert(build_doc(tmp_path / "b.docx", paper2, [q2])).written
    return project


def _build(project, version, note="test build"):
    evaluation = project.project_root / "data/evaluation"
    return build_dataset(
        project_root=project.project_root,
        records_dir=project.records_dir,
        datasets_dir=evaluation / "datasets",
        changelog_path=evaluation / "CHANGELOG.md",
        config=CONFIG,
        version=version,
        note=note,
        today=date(2026, 12, 6),
    )


def test_first_build_writes_dataset_manifest_and_changelog(converted):
    result = _build(converted, "0.1", "pilot")
    datasets = converted.project_root / "data/evaluation/datasets"
    lines = (datasets / "eval-all-v0.1.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["record_id"] for x in lines] == [
        "UCCD2103_MAY2024-Q1A",
        "UCCD2103_MAY2025-Q2A",
    ]
    manifest = json.loads((datasets / "eval-all-v0.1.manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["by_split"] == {"development": 1, "validation": 1}
    assert manifest["counts"]["assets"] == 1
    assert result.added == ["UCCD2103_MAY2024-Q1A", "UCCD2103_MAY2025-Q2A"]
    changelog = (converted.project_root / "data/evaluation/CHANGELOG.md").read_text(
        encoding="utf-8"
    )
    assert "## v0.1 — 2026-12-06" in changelog and "pilot" in changelog


def test_versions_are_immutable_and_must_increase(converted):
    _build(converted, "0.2")
    with pytest.raises(DatasetBuildError, match="already exists"):
        _build(converted, "0.2")
    with pytest.raises(DatasetBuildError, match="must be newer"):
        _build(converted, "0.1")


def test_second_build_reports_changes_and_refuses_no_op(converted):
    _build(converted, "0.1")
    with pytest.raises(DatasetBuildError, match="no changes"):
        _build(converted, "0.2")

    path = converted.records_dir / "UCCD2103_MAY2025.jsonl"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["question"]["marks"] = 7
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    result = _build(converted, "0.2", "fixed marks")
    assert result.changed == ["UCCD2103_MAY2025-Q2A"] and result.added == []
    changelog = (converted.project_root / "data/evaluation/CHANGELOG.md").read_text(
        encoding="utf-8"
    )
    assert changelog.index("## v0.2") < changelog.index("## v0.1")  # newest first


def test_rejects_split_that_differs_from_approved_config(converted):
    path = converted.records_dir / "UCCD2103_MAY2024.jsonl"
    path.write_text(
        path.read_text(encoding="utf-8").replace('"development"', '"test"'), encoding="utf-8"
    )
    with pytest.raises(DatasetBuildError, match="approved 'development'"):
        _build(converted, "0.1")


def test_rejects_modified_or_missing_asset_files(converted):
    image = next((converted.assets_root / "question_images").glob("*.png"))
    image.write_bytes(png_bytes(color=200))
    with pytest.raises(DatasetBuildError, match="hash mismatch"):
        _build(converted, "0.1")
    image.unlink()
    with pytest.raises(DatasetBuildError, match="file missing"):
        _build(converted, "0.1")


def test_rejects_duplicates_bad_version_and_empty_note(converted):
    src = converted.records_dir / "UCCD2103_MAY2024.jsonl"
    (converted.records_dir / "copy.jsonl").write_text(
        src.read_text(encoding="utf-8"), encoding="utf-8"
    )
    with pytest.raises(DatasetBuildError, match="duplicate record_id"):
        _build(converted, "0.1")
    with pytest.raises(DatasetBuildError, match="MAJOR.MINOR"):
        _build(converted, "v1")
    with pytest.raises(DatasetBuildError, match="change note"):
        _build(converted, "0.1", note=" ")


def test_exclusions_drop_records_and_are_recorded(converted):
    evaluation = converted.project_root / "data/evaluation"
    config = {**CONFIG, "exclusions": {"UCCD2103_MAY2025-Q2A": "exact repeat of a dev question"}}
    result = build_dataset(
        project_root=converted.project_root,
        records_dir=converted.records_dir,
        datasets_dir=evaluation / "datasets",
        changelog_path=evaluation / "CHANGELOG.md",
        config=config,
        version="0.1",
        note="with exclusion",
        today=date(2026, 12, 6),
    )
    assert [r.record_id for r in result.records] == ["UCCD2103_MAY2024-Q1A"]
    assert result.excluded == {"UCCD2103_MAY2025-Q2A": "exact repeat of a dev question"}
    manifest = json.loads(
        (evaluation / "datasets/eval-all-v0.1.manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["excluded"] == {"UCCD2103_MAY2025-Q2A": "exact repeat of a dev question"}
    assert manifest["counts"]["records"] == 1
    changelog = (evaluation / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "Excluded (1):** UCCD2103_MAY2025-Q2A (exact repeat of a dev question)" in changelog


def test_exclusion_of_unknown_record_or_without_reason_is_rejected(converted):
    evaluation = converted.project_root / "data/evaluation"
    for exclusions, message in [
        ({"UCCD2103_MAY2025-Q9Z": "typo"}, "not a converted record"),
        ({"UCCD2103_MAY2025-Q2A": " "}, "needs a reason"),
    ]:
        with pytest.raises(DatasetBuildError, match=message):
            build_dataset(
                project_root=converted.project_root,
                records_dir=converted.records_dir,
                datasets_dir=evaluation / "datasets",
                changelog_path=evaluation / "CHANGELOG.md",
                config={**CONFIG, "exclusions": exclusions},
                version="0.1",
                note="bad exclusion",
            )
