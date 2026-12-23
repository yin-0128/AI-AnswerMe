"""Configs of removed experiments must be refused, not run without their setting."""

import json
from pathlib import Path

import pytest

from ai_answerme.application.answering import LAST_WITH_EXPERIMENTS, reject_removed_settings
from ai_answerme.domain.removed import RemovedSettingError
from ai_answerme.retrieval.retrievers import (
    LAST_WITH_SEARCH_EXPERIMENTS,
    reject_removed_retriever,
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
SEARCH_NEEDS_REMOVED = {
    "retrieval-0.3-hybrid",
    "retrieval-0.6-rerank30-gpu",
    "retrieval-0.7-rerank30-rrf-gpu",
    "retrieval-0.8-dense-ctx",
    "retrieval-0.9-dense-ctx-rrf",
    "retrieval-0.10-rewrite",
    "retrieval-0.11-rewrite-short",
    "retrieval-0.13-parent-child-rrf",
    "retrieval-0.15-hybrid",
    "retrieval-0.16-hybrid-w",
    "retrieval-0.17-pc-glossary",
    "retrieval-0.18-pc-glossary2",
}
SEARCH_CONFIGS = sorted(CONFIGS.rglob("retrieval*.json"))
ALL = [p for p in sorted(CONFIGS.rglob("*.json")) if p.name.startswith(("gen", "route-"))]


@pytest.mark.parametrize("path", ALL, ids=lambda p: p.stem)
def test_only_configs_of_removed_experiments_are_refused(path):
    config = json.loads(path.read_text(encoding="utf-8"))
    if path.stem in NEEDS_REMOVED:
        with pytest.raises(RemovedSettingError, match=LAST_WITH_EXPERIMENTS):
            reject_removed_settings(config)
    else:
        reject_removed_settings(config)


@pytest.mark.parametrize("path", SEARCH_CONFIGS, ids=lambda p: p.stem)
def test_only_search_configs_of_removed_experiments_are_refused(path):
    config = json.loads(path.read_text(encoding="utf-8"))
    version = config["config_version"]
    if path.stem in SEARCH_NEEDS_REMOVED:
        with pytest.raises(RemovedSettingError, match=LAST_WITH_SEARCH_EXPERIMENTS) as error:
            reject_removed_retriever(config["retriever"], version)
        assert version in str(error.value)
    else:
        reject_removed_retriever(config["retriever"], version)
