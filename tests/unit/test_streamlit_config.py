"""The student app's Streamlit settings (threat-model.md §1): local only, no telemetry."""

import tomllib
from pathlib import Path

import pytest

CONFIG = Path(__file__).resolve().parents[2] / ".streamlit" / "config.toml"


def _settings() -> dict:
    return tomllib.loads(CONFIG.read_text(encoding="utf-8"))


def test_app_listens_on_localhost_only():
    assert _settings()["server"]["address"] == "127.0.0.1"


def test_usage_statistics_are_off():
    assert _settings()["browser"]["gatherUsageStats"] is False


def test_error_details_and_developer_tools_are_hidden():
    s = _settings()
    assert s["client"]["showErrorDetails"] == "none"
    assert s["client"]["toolbarMode"] == "viewer"


def test_every_setting_is_a_real_streamlit_option():
    config = pytest.importorskip("streamlit.config")
    options = config.get_config_options()
    for section, values in _settings().items():
        for key in values:
            assert f"{section}.{key}" in options, f"unknown Streamlit option {section}.{key}"
