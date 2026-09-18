"""Generate structured job analysis from a JD and candidate profile."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import HTTPException, status
from pydantic import ValidationError

from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.job_analyses.domain import JobAnalysis, JobAnalysisContent
from job_radar.job_analyses.fingerprints import analysis_input_fingerprint
from job_radar.job_analyses.repository import JobAnalysisRepository
from job_radar.jobs.repository import JobRepository
from job_radar.llm.budget import TaskBudgetContext
from job_radar.llm.port import LLMPort
from job_radar.llm.prompts import load_prompt
from job_radar.llm.runtime import ModelProviderError
from job_radar.profiles.repository import CandidateProfileRepository

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]


class JobAnalysisService:
    def __init__(self, uow_factory: UnitOfWorkFactory, llm: LLMPort) -> None:
        self._uow_factory = uow_factory
        self._llm = llm

    async def list_for_user(self, user_id: uuid.UUID) -> list[JobAnalysis]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await JobAnalysisRepository(uow.session).list_for_user(user_id)

    async def generate_content(
        self, user_id: uuid.UUID, job_id: uuid.UUID, *, budget: TaskBudgetContext | None = None
    ) -> JobAnalysisContent:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            profile = await CandidateProfileRepository(uow.session).get_for_user(user_id)
            job = await JobRepository(uow.session).get_for_user(user_id, job_id)
        if profile is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="请先完善候选人资料。")
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="未找到该职位，或该职位不属于当前用户。",
            )

        expected_output = {
            "summary": "string",
            "matched_strengths": ["string"],
            "skill_gaps": ["string"],
            "resume_suggestions": ["string"],
            "self_introduction": "string",
            "project_pitch": ["string"],
            "interview_focus": ["string"],
        }
        raw = await self._llm.generate_json(
            load_prompt("job_deep_analysis.txt"),
            {
                "operation": "analyze_job",
                "job": {
                    "company": job.company,
                    "title": job.title,
                    "city": job.city,
                    "requirements": list(job.requirements),
                    "responsibilities": list(job.responsibilities),
                    "raw_text": job.raw_text[:16_000],
                },
                "candidate": {
                    "target_roles": list(profile.target_roles),
                    "target_cities": list(profile.target_cities),
                    "skills": list(profile.skills),
                    "experience_keywords": list(profile.experience_keywords),
                    "availability": profile.availability,
                },
                "expected_output": expected_output,
            }, budget=budget,
        )
        try:
            content = JobAnalysisContent.model_validate(raw)
        except ValidationError as exc:
            raise ModelProviderError("岗位分析模型返回的结构不完整。") from exc

        return content

    async def target_snapshot(self, user_id: uuid.UUID, job_id: uuid.UUID) -> dict[str, str]:
        """Return the exact JD fingerprint that a confirmation must revalidate."""
        async with self._uow_factory() as uow:
            assert uow.session is not None
            job = await JobRepository(uow.session).get_for_user(user_id, job_id)
            profile = await CandidateProfileRepository(uow.session).get_for_user(user_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到目标职位。")
        if profile is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="请先完善候选人资料。")
        return {"job_id": str(job.id), "input_fingerprint": analysis_input_fingerprint(job, profile)}

    async def commit_generated(
        self, user_id: uuid.UUID, job_id: uuid.UUID, content: JobAnalysisContent
    ) -> JobAnalysis:
        """M6's business command; callers must have validated a confirmed preview."""
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await JobAnalysisRepository(uow.session).save(user_id, job_id, content)

    async def generate(self, user_id: uuid.UUID, job_id: uuid.UUID) -> JobAnalysis:
        """Legacy professional-page behavior: generate then save in one operation."""
        return await self.commit_generated(user_id, job_id, await self.generate_content(user_id, job_id))
