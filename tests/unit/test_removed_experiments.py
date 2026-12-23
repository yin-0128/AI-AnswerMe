"""Configs of removed experiments must be refused, not run without their setting."""

import json
from pathlib import Path

import pytest

from ai_answerme.application.answering import (
    LAST_WITH_EXPERIMENTS,
    RemovedSettingError,
    reject_removed_settings,
)

CONFIGS = Path(__file__).resolve().parents[2] / "configs"
NEEDS_REMOVED = {
    "gen-0.10-exp",
    "gen-0.11-exp-ctx12",
    "gen-0.16-calc",
    "gen-0.17-think-calc",
    "gen-0.28-think-long-pc-rescue",
    "route-1.2-retry",
}
ALL = [p for p in sorted(CONFIGS.rglob("*.json")) if p.name.startswith(("gen", "route-"))]


@pytest.mark.parametrize("path", ALL, ids=lambda p: p.stem)
def test_only_configs_of_removed_experiments_are_refused(path):
    config = json.loads(path.read_text(encoding="utf-8"))
    if path.stem in NEEDS_REMOVED:
        with pytest.raises(RemovedSettingError, match=LAST_WITH_EXPERIMENTS):
            reject_removed_settings(config)
    else:
        reject_removed_settings(config)
