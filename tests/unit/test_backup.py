import json
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from ai_answerme.storage.backup import BackupError, create_backup


def _make_project(root: Path) -> Path:
    (root / "data/raw/oosad").mkdir(parents=True)
    (root / "data/raw/oosad/notes.pptx").write_bytes(b"fake-pptx")
    (root / "data/evaluation").mkdir(parents=True)
    (root / "data/evaluation/eval.jsonl").write_text('{"record_id": "X"}\n')
    (root / "src").mkdir()
    (root / "src/code.py").write_text("print('not backed up')")
    return root


def test_backup_contains_data_and_manifest(tmp_path):
    project = _make_project(tmp_path / "proj")
    archive = create_backup(project, tmp_path / "backups")

    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        manifest = json.loads(zf.read("MANIFEST.json"))
    assert {"data/raw/oosad/notes.pptx", "data/evaluation/eval.jsonl"} <= names
    assert "src/code.py" not in names
    assert set(manifest["files"]) == {"data/raw/oosad/notes.pptx", "data/evaluation/eval.jsonl"}


def test_rejects_destination_inside_project(tmp_path):
    project = _make_project(tmp_path / "proj")
    with pytest.raises(BackupError):
        create_backup(project, project / "data" / "backups")


def test_keeps_only_newest_backups(tmp_path):
    project = _make_project(tmp_path / "proj")
    dest = tmp_path / "backups"
    for day in range(1, 5):
        create_backup(project, dest, keep=2, now=datetime(2026, 12, day))
    kept = sorted(p.name for p in dest.glob("*.zip"))
    assert kept == ["ai-answerme-data-20261203-000000.zip", "ai-answerme-data-20261204-000000.zip"]


def test_does_not_delete_unrelated_files(tmp_path):
    project = _make_project(tmp_path / "proj")
    dest = tmp_path / "backups"
    dest.mkdir()
    (dest / "my-photos.zip").write_bytes(b"x")
    create_backup(project, dest, keep=1)
    assert (dest / "my-photos.zip").exists()


def test_fails_when_nothing_to_back_up(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(BackupError):
        create_backup(tmp_path / "empty", tmp_path / "backups")


def test_backup_includes_scored_reports(tmp_path):
    # reports/ holds scored runs and the owner's calibration scores, which cannot be
    # regenerated (progress log 2026-12-10).
    project = _make_project(tmp_path / "proj")
    (project / "reports/generation").mkdir(parents=True)
    (project / "reports/generation/run.scores.json").write_text('{"scores": {}}')
    archive = create_backup(project, tmp_path / "backups")
    with zipfile.ZipFile(archive) as zf:
        assert "reports/generation/run.scores.json" in zf.namelist()


def test_backup_includes_saved_chats_and_ratings(tmp_path):
    project = _make_project(tmp_path / "proj")
    for name in ("data/chats/c1.jsonl", "data/traces/feedback.jsonl"):
        (project / name).parent.mkdir(parents=True)
        (project / name).write_text("{}\n")
    with zipfile.ZipFile(create_backup(project, tmp_path / "backups")) as zf:
        assert {"data/chats/c1.jsonl", "data/traces/feedback.jsonl"} <= set(zf.namelist())
