"""Error for configs of experiments whose code was removed.

The configs stay in ``configs/experiments`` as records of the reported results. Running one
must stop with the commit that still has the code, never quietly ignore the setting.
"""

from __future__ import annotations


class RemovedSettingError(ValueError):
    def __init__(self, config_version: str | None, name: str, commit: str):
        super().__init__(
            f"config {config_version} uses {name}, which was removed. "
            f"Check out commit {commit} to run it."
        )
