"""PostgreSQL adapter for one current deep analysis per user and job."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.db.models import JobAnalysisRecord
from job_radar.job_analyses.domain import JobAnalysis, JobAnalysisContent


def _domain(record: JobAnalysisRecord) -> JobAnalysis:
    return JobAnalysis(
        id=record.id,
        user_id=record.user_id,
        job_id=record.job_id,
        content=JobAnalysisContent.model_validate(record.content),
        version=record.version,
    )


class JobAnalysisRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_user(self, user_id: uuid.UUID) -> list[JobAnalysis]:
        result = await self._session.execute(
            select(JobAnalysisRecord)
            .where(JobAnalysisRecord.user_id == user_id)
            .order_by(JobAnalysisRecord.updated_at.desc())
        )
        return [_domain(record) for record in result.scalars()]

    async def save(
        self, user_id: uuid.UUID, job_id: uuid.UUID, content: JobAnalysisContent
    ) -> JobAnalysis:
        result = await self._session.execute(
            select(JobAnalysisRecord).where(
                JobAnalysisRecord.user_id == user_id,
                JobAnalysisRecord.job_id == job_id,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = JobAnalysisRecord(user_id=user_id, job_id=job_id)
            self._session.add(record)
        else:
            record.version += 1
        record.content = content.model_dump(mode="json")
        await self._session.flush()
        return _domain(record)
