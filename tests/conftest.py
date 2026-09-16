"""Keep runtime model configuration isolated from developer settings."""

from pathlib import Path

import pytest
from _pytest.monkeypatch import MonkeyPatch


@pytest.fixture(autouse=True)
def isolated_model_settings(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(
        "JOB_RADAR_MODEL_SETTINGS_PATH", str(tmp_path / "model_settings.json")
    )
