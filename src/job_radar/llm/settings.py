"""Persistent runtime model configuration."""
from __future__ import annotations

import os
from pathlib import Path
from threading import RLock
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Provider = Literal[
    "fake",
    "deepseek",
    "openai",
    "openrouter",
    "ollama",
    "dashscope",
    "moonshot",
    "zhipu",
    "siliconflow",
    "minimax",
    "custom",
]

class RuntimeModelSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    chat_provider: Provider = "fake"
    chat_api_key: str | None = None
    chat_base_url: str = ""
    chat_model: str = ""
    embedding_provider: Provider = "fake"
    embedding_api_key: str | None = None
    embedding_base_url: str = ""
    embedding_model: str = ""
    embedding_dimensions: int = Field(default=512, ge=512, le=512)

class ModelSettingsStore:
    def __init__(self, path: str) -> None:
        self._path = Path(path)
        self._lock = RLock()

    def load(self) -> RuntimeModelSettings:
        with self._lock:
            if not self._path.exists():
                return RuntimeModelSettings()
            try:
                return RuntimeModelSettings.model_validate_json(
                    self._path.read_text(encoding="utf-8")
                )
            except (OSError, ValueError) as exc:
                raise RuntimeError("MODEL_SETTINGS_INVALID") from exc

    def save(self, settings: RuntimeModelSettings) -> RuntimeModelSettings:
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(f"{self._path.suffix}.tmp")
            temporary.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
            os.replace(temporary, self._path)
        return settings
