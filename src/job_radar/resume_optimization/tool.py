"""Non-persistent resume optimization tool for the RAG answer agent."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.jobs.domain import Job
from job_radar.jobs.repository import JobRepository
from job_radar.rag.domain import KnowledgeDocument
from job_radar.rag.repository import RagRepository
from job_radar.resume_optimization.selection import is_resume_file
from job_radar.resume_optimization.service import ResumeOptimizationService

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]


class ResumeOptimizationTool:
    """Resolve user-owned inputs and run the existing non-persistent service."""

    name = "optimize_resume_for_job"

    def __init__(self, uow_factory: UnitOfWorkFactory, service: ResumeOptimizationService) -> None:
        self._uow_factory = uow_factory
        self._service = service

    async def execute(self, user_id: uuid.UUID, arguments: dict[str, str]) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            documents = await RagRepository(uow.session).list_documents(user_id)
            jobs = await JobRepository(uow.session).list_for_user(
                user_id, limit=30, offset=0, city=None, query=None
            )

        resume = self._resolve_resume(documents, arguments)
        if resume is None:
            return {
                "tool": self.name,
                "error": "resume_selection_required",
                "message": "请选择文件名含“简历”的简历文件。",
                "available_resumes": [
                    item.title for item in documents if is_resume_file(item.title, item.metadata)
                ],
            }
        job = self._resolve_job(jobs, arguments)
        if job is None:
            return {
                "tool": self.name,
                "error": "job_selection_required",
                "message": "请在提问中说明目标职位，或到简历优化页面选择职位。",
                "available_jobs": [f"{item.title} · {item.company}" for item in jobs],
            }

        result = await self._service.generate(user_id, resume.id, job.id)
        return {
            "tool": self.name,
            "persisted": False,
            "resume": {"id": str(resume.id), "title": resume.title},
            "job": {"id": str(job.id), "title": job.title, "company": job.company},
            "optimization": result.content.model_dump(),
        }

    @staticmethod
    def _resolve_resume(
        documents: list[KnowledgeDocument], arguments: dict[str, str]
    ) -> KnowledgeDocument | None:
        candidates = [item for item in documents if is_resume_file(item.title, item.metadata)]
        selected_id = _parse_uuid(arguments.get("resume_document_id", ""))
        if selected_id is not None:
            return next((item for item in candidates if item.id == selected_id), None)
        name = arguments.get("resume_name", "").strip().casefold()
        if name:
            matches = [item for item in candidates if name in item.title.casefold()]
            return matches[0] if len(matches) == 1 else None
        return candidates[0] if len(candidates) == 1 else None

    @staticmethod
    def _resolve_job(jobs: list[Job], arguments: dict[str, str]) -> Job | None:
        selected_id = _parse_uuid(arguments.get("job_id", ""))
        if selected_id is not None:
            return next((item for item in jobs if item.id == selected_id), None)
        name = arguments.get("job_title", "").strip().casefold()
        if name:
            matches = [
                item
                for item in jobs
                if name in item.title.casefold() or name in item.company.casefold()
            ]
            return matches[0] if len(matches) == 1 else None
        return jobs[0] if len(jobs) == 1 else None


def _parse_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except (TypeError, ValueError):
        return None
