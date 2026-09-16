"""Provider-neutral LLM contract."""

from __future__ import annotations

from typing import Any, Protocol


class LLMPort(Protocol):
    async def generate_json(
        self, system_prompt: str, payload: dict[str, Any]
    ) -> dict[str, Any]: ...
