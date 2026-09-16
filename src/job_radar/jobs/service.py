"""Application service for importing and listing jobs."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.jobs.domain import Job, JobInput
from job_radar.jobs.normalization import extract_known_skills, extract_responsibilities
from job_radar.jobs.repository import JobRepository
from job_radar.llm.port import LLMPort
from job_radar.llm.prompts import load_prompt

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]


class JobService:
    """Coordinates user-scoped JD writes and reads."""

    def __init__(self, uow_factory: UnitOfWorkFactory, llm: LLMPort | None = None) -> None:
        self._uow_factory = uow_factory
        self._llm = llm

    async def extract_job_fields(self, raw_text: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Extract transparent JD labels with the configured chat model and a safe fallback."""
        if self._llm is None:
            return extract_known_skills(raw_text), extract_responsibilities(raw_text)
        try:
            raw = await self._llm.generate_json(
                load_prompt("job_requirement_extraction.txt"),
                {"operation": "extract_job_requirements", "job_description": raw_text},
            )
            result = _JobExtraction.model_validate(raw)
            skills = _clean_items(result.skill_tags, limit=30)
            responsibilities = _clean_items(result.responsibilities, limit=12)
            if skills or responsibilities:
                return skills, responsibilities
        except (ValidationError, ValueError, RuntimeError):
            pass
        return extract_known_skills(raw_text), extract_responsibilities(raw_text)

    async def import_job(self, job: JobInput) -> tuple[Job, bool]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await JobRepository(uow.session).save_or_get_duplicate(job)

    async def list_jobs(
        self, user_id: uuid.UUID, *, limit: int, offset: int, city: str | None, query: str | None
    ) -> list[Job]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await JobRepository(uow.session).list_for_user(
                user_id, limit=limit, offset=offset, city=city, query=query
            )

    async def get_job(self, user_id: uuid.UUID, job_id: uuid.UUID) -> Job:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            job = await JobRepository(uow.session).get_for_user(user_id, job_id)
            if job is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="未找到该职位，或该职位不属于当前用户。",
                )
            return job

    async def delete_job(self, user_id: uuid.UUID, job_id: uuid.UUID) -> None:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            if not await JobRepository(uow.session).delete_for_user(user_id, job_id):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="JOB_NOT_FOUND")

    async def refresh_extracted_fields(self, user_id: uuid.UUID, job_id: uuid.UUID) -> Job:
        job = await self.get_job(user_id, job_id)
        requirements, responsibilities = await self.extract_job_fields(job.raw_text)
        async with self._uow_factory() as uow:
            assert uow.session is not None
            refreshed = await JobRepository(uow.session).replace_extracted_fields(
                user_id, job_id, requirements, responsibilities
            )
            if refreshed is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="JOB_NOT_FOUND")
            return refreshed


class _JobExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    skill_tags: list[str] = Field(default_factory=list, max_length=30)
    responsibilities: list[str] = Field(default_factory=list, max_length=12)


def _clean_items(items: list[str], *, limit: int) -> tuple[str, ...]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in items:
        value = " ".join(item.split()).strip()
        key = value.casefold()
        if len(value) < 2 or len(value) > 80 or key in seen:
            continue
        seen.add(key)
        cleaned.append(value)
        if len(cleaned) == limit:
            break
    return tuple(cleaned)
