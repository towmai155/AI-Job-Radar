"""Read-only tools available to the knowledge-answer orchestrator."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from job_radar.db.models import (
    ApplicationEventRecord,
    ApplicationRecord,
    CandidateProfileRecord,
    InterviewReportRecord,
    InterviewSessionRecord,
    InterviewTurnRecord,
    JobAnalysisRecord,
    UserMemoryRecord,
)
from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.jobs.repository import JobRepository
from job_radar.resume_optimization.tool import ResumeOptimizationTool

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    arguments: dict[str, str] = Field(default_factory=dict)


class ToolPlan(BaseModel):
    model_config = ConfigDict(extra="ignore")

    calls: list[ToolCall] = Field(default_factory=list, max_length=2)


class ReadOnlyQaTools:
    """Small user-scoped tool surface with one explicitly non-persistent action."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        resume_optimization: ResumeOptimizationTool | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._resume_optimization = resume_optimization

    async def list_jobs(self, user_id: uuid.UUID) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            jobs = await JobRepository(uow.session).list_for_user(
                user_id, limit=20, offset=0, city=None, query=None
            )
        return {
            "tool": "list_jobs",
            "jobs": [
                {"id": str(job.id), "company": job.company, "title": job.title, "city": job.city}
                for job in jobs
            ],
        }

    async def get_job_detail(self, user_id: uuid.UUID, job_id: str) -> dict[str, Any]:
        try:
            parsed_id = uuid.UUID(job_id)
        except ValueError:
            return {"tool": "get_job_detail", "error": "invalid job_id"}
        async with self._uow_factory() as uow:
            assert uow.session is not None
            job = await JobRepository(uow.session).get_for_user(user_id, parsed_id)
        if job is None:
            return {"tool": "get_job_detail", "error": "job not found"}
        return {
            "tool": "get_job_detail",
            "job": {
                "id": str(job.id),
                "company": job.company,
                "title": job.title,
                "city": job.city,
                "requirements": list(job.requirements),
                "responsibilities": list(job.responsibilities),
                "raw_text": job.raw_text[:8000],
            },
        }

    async def get_job_analysis(self, user_id: uuid.UUID, job_id: str) -> dict[str, Any]:
        try:
            parsed_id = uuid.UUID(job_id)
        except ValueError:
            return {"tool": "get_job_analysis", "error": "invalid job_id"}
        async with self._uow_factory() as uow:
            assert uow.session is not None
            result = await uow.session.execute(
                select(JobAnalysisRecord).where(
                    JobAnalysisRecord.user_id == user_id, JobAnalysisRecord.job_id == parsed_id
                )
            )
        record = result.scalar_one_or_none()
        return {"tool": "get_job_analysis", "analysis": record.content if record else None}

    async def list_applications(self, user_id: uuid.UUID) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            result = await uow.session.execute(
                select(ApplicationRecord)
                .where(ApplicationRecord.user_id == user_id)
                .order_by(ApplicationRecord.updated_at.desc())
                .limit(30)
            )
        return {
            "tool": "list_applications",
            "applications": [
                {
                    "id": str(item.id),
                    "job_id": str(item.job_id),
                    "status": item.status,
                    "updated_at": item.updated_at.isoformat() if item.updated_at else None,
                }
                for item in result.scalars()
            ],
        }

    async def list_interview_reports(self, user_id: uuid.UUID) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            result = await uow.session.execute(
                select(InterviewSessionRecord, InterviewReportRecord)
                .join(
                    InterviewReportRecord,
                    InterviewReportRecord.session_id == InterviewSessionRecord.id,
                )
                .where(InterviewSessionRecord.user_id == user_id)
                .order_by(InterviewReportRecord.created_at.desc())
                .limit(20)
            )
        return {
            "tool": "list_interview_reports",
            "reports": [
                {
                    "session_id": str(session.id),
                    "job_id": str(session.job_id) if session.job_id else None,
                    "target_role": session.target_role,
                    "total_score": report.total_score,
                    "gaps": report.gaps,
                    "weak_categories": report.weak_categories,
                    "summary": report.summary,
                }
                for session, report in result.all()
            ],
        }

    async def get_profile(self, user_id: uuid.UUID) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            result = await uow.session.execute(
                select(CandidateProfileRecord).where(CandidateProfileRecord.user_id == user_id)
            )
        profile = result.scalar_one_or_none()
        return {
            "tool": "get_profile",
            "profile": None
            if profile is None
            else {
                "target_roles": profile.target_roles,
                "target_cities": profile.target_cities,
                "skills": profile.skills,
                "experience_keywords": profile.experience_keywords,
                "availability": profile.availability,
            },
        }

    async def list_job_analyses(self, user_id: uuid.UUID) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            result = await uow.session.execute(
                select(JobAnalysisRecord)
                .where(JobAnalysisRecord.user_id == user_id)
                .order_by(JobAnalysisRecord.updated_at.desc())
                .limit(30)
            )
        return {
            "tool": "list_job_analyses",
            "analyses": [
                {"job_id": str(item.job_id), "content": item.content, "version": item.version}
                for item in result.scalars()
            ],
        }

    async def list_memories(self, user_id: uuid.UUID) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            result = await uow.session.execute(
                select(UserMemoryRecord)
                .where(UserMemoryRecord.user_id == user_id)
                .order_by(UserMemoryRecord.updated_at.desc())
                .limit(30)
            )
        return {
            "tool": "list_memories",
            "memories": [
                {"id": str(item.id), "kind": item.kind, "content": item.content}
                for item in result.scalars()
            ],
        }

    async def get_interview_session(self, user_id: uuid.UUID, session_id: str) -> dict[str, Any]:
        try:
            parsed_id = uuid.UUID(session_id)
        except ValueError:
            return {"tool": "get_interview_session", "error": "invalid session_id"}
        async with self._uow_factory() as uow:
            assert uow.session is not None
            result = await uow.session.execute(
                select(InterviewSessionRecord).where(
                    InterviewSessionRecord.id == parsed_id,
                    InterviewSessionRecord.user_id == user_id,
                )
            )
            session = result.scalar_one_or_none()
            if session is None:
                return {"tool": "get_interview_session", "error": "session not found"}
            turns = await uow.session.execute(
                select(InterviewTurnRecord)
                .where(InterviewTurnRecord.session_id == parsed_id)
                .order_by(InterviewTurnRecord.position)
            )
        return {
            "tool": "get_interview_session",
            "session": {
                "id": str(session.id),
                "target_role": session.target_role,
                "status": session.status,
                "turns": [
                    {
                        "prompt": turn.prompt,
                        "answer": turn.answer,
                        "total_score": turn.total_score,
                        "feedback": turn.feedback,
                        "gaps": turn.gaps,
                    }
                    for turn in turns.scalars()
                ],
            },
        }

    async def get_application_detail(
        self, user_id: uuid.UUID, application_id: str
    ) -> dict[str, Any]:
        try:
            parsed_id = uuid.UUID(application_id)
        except ValueError:
            return {"tool": "get_application_detail", "error": "invalid application_id"}
        async with self._uow_factory() as uow:
            assert uow.session is not None
            result = await uow.session.execute(
                select(ApplicationRecord).where(
                    ApplicationRecord.id == parsed_id, ApplicationRecord.user_id == user_id
                )
            )
            application = result.scalar_one_or_none()
            if application is None:
                return {"tool": "get_application_detail", "error": "application not found"}
            events = await uow.session.execute(
                select(ApplicationEventRecord)
                .where(ApplicationEventRecord.application_id == parsed_id)
                .order_by(ApplicationEventRecord.created_at)
            )
        return {
            "tool": "get_application_detail",
            "application": {
                "id": str(application.id),
                "job_id": str(application.job_id),
                "status": application.status,
                "draft": application.draft,
                "events": [
                    {
                        "from_status": item.from_status,
                        "to_status": item.to_status,
                        "reason": item.reason,
                    }
                    for item in events.scalars()
                ],
            },
        }

    async def execute(self, user_id: uuid.UUID, call: ToolCall) -> dict[str, Any]:
        if call.name == "list_jobs":
            return await self.list_jobs(user_id)
        if call.name == "get_job_detail":
            return await self.get_job_detail(user_id, call.arguments.get("job_id", ""))
        if call.name == "get_job_analysis":
            return await self.get_job_analysis(user_id, call.arguments.get("job_id", ""))
        if call.name == "list_applications":
            return await self.list_applications(user_id)
        if call.name == "list_interview_reports":
            return await self.list_interview_reports(user_id)
        if call.name == "get_profile":
            return await self.get_profile(user_id)
        if call.name == "list_job_analyses":
            return await self.list_job_analyses(user_id)
        if call.name == "list_memories":
            return await self.list_memories(user_id)
        if call.name == "get_interview_session":
            return await self.get_interview_session(user_id, call.arguments.get("session_id", ""))
        if call.name == "get_application_detail":
            return await self.get_application_detail(
                user_id, call.arguments.get("application_id", "")
            )
        if call.name == "optimize_resume_for_job" and self._resume_optimization is not None:
            return await self._resume_optimization.execute(user_id, call.arguments)
        return {"tool": call.name, "error": "tool not allowed"}
