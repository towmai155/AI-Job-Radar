"""Tests for LLM-backed JD field extraction."""

from __future__ import annotations

from typing import Any

import pytest

from job_radar.jobs.service import JobService


class _ExtractionModel:
    async def generate_json(self, system_prompt: str, payload: dict[str, Any], *, budget=None) -> dict[str, Any]:
        assert payload["operation"] == "extract_job_requirements"
        return {
            "skill_tags": ["Python", "Postgres", "Python", "", "x" * 81],
            "responsibilities": ["设计并维护检索服务", "设计并维护检索服务"],
        }


@pytest.mark.asyncio
async def test_job_import_uses_llm_extraction_and_normalizes_duplicates() -> None:
    service = JobService(lambda: None, _ExtractionModel())  # type: ignore[arg-type]

    skills, responsibilities = await service.extract_job_fields("任意 JD")

    assert skills == ("Python", "Postgres")
    assert responsibilities == ("设计并维护检索服务",)
