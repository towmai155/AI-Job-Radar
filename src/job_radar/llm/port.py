"""Provider-neutral LLM contract."""

from __future__ import annotations

from typing import Any, Protocol

from job_radar.llm.budget import TaskBudgetContext


class LLMPort(Protocol):
    async def generate_json(
        self, system_prompt: str, payload: dict[str, Any], *, budget: TaskBudgetContext | None = None
    ) -> dict[str, Any]: ...
