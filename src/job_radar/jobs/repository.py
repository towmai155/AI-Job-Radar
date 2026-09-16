"""Job persistence adapter."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.db.models import JobRecord, UserRecord
from job_radar.jobs.domain import Job, JobInput
from job_radar.jobs.normalization import content_hash


def _to_job(record: JobRecord) -> Job:
    return Job(
        id=record.id,
        user_id=record.user_id,
        company=record.company,
        title=record.title,
        city=record.city,
        source_url=record.source_url,
        source_kind=record.source_kind,
        raw_text=record.raw_text,
        requirements=tuple(record.requirements),
        responsibilities=tuple(record.responsibilities),
    )


class JobRepository:
    """Persists user-scoped job descriptions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save_or_get_duplicate(self, job: JobInput) -> tuple[Job, bool]:
        await self._ensure_user(job.user_id)
        digest = content_hash(job.company, job.title, job.city or "", job.raw_text)
        existing = await self._session.execute(
            select(JobRecord).where(
                JobRecord.user_id == job.user_id, JobRecord.content_hash == digest
            )
        )
        record = existing.scalar_one_or_none()
        if record is not None:
            return _to_job(record), True

        record = JobRecord(
            user_id=job.user_id,
            company=job.company,
            title=job.title,
            city=job.city,
            source_url=job.source_url,
            source_kind=job.source_kind,
            raw_text=job.raw_text,
            content_hash=digest,
            requirements=list(job.requirements),
            responsibilities=list(job.responsibilities),
        )
        self._session.add(record)
        await self._session.flush()
        return _to_job(record), False

    async def list_for_user(
        self, user_id: uuid.UUID, *, limit: int, offset: int, city: str | None, query: str | None
    ) -> list[Job]:
        statement = (
            select(JobRecord)
            .where(JobRecord.user_id == user_id)
            .order_by(JobRecord.created_at.desc())
        )
        if city:
            statement = statement.where(JobRecord.city == city)
        if query:
            pattern = f"%{query.strip()}%"
            statement = statement.where(
                JobRecord.title.ilike(pattern) | JobRecord.company.ilike(pattern)
            )
        result = await self._session.execute(statement.limit(limit).offset(offset))
        return [_to_job(record) for record in result.scalars().all()]

    async def get_for_user(self, user_id: uuid.UUID, job_id: uuid.UUID) -> Job | None:
        result = await self._session.execute(
            select(JobRecord).where(JobRecord.user_id == user_id, JobRecord.id == job_id)
        )
        record = result.scalar_one_or_none()
        return _to_job(record) if record else None

    async def delete_for_user(self, user_id: uuid.UUID, job_id: uuid.UUID) -> bool:
        result = await self._session.execute(
            delete(JobRecord).where(JobRecord.user_id == user_id, JobRecord.id == job_id)
        )
        return bool(result.rowcount)

    async def replace_extracted_fields(
        self,
        user_id: uuid.UUID,
        job_id: uuid.UUID,
        requirements: tuple[str, ...],
        responsibilities: tuple[str, ...],
    ) -> Job | None:
        result = await self._session.execute(
            select(JobRecord).where(JobRecord.user_id == user_id, JobRecord.id == job_id)
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None
        record.requirements = list(requirements)
        record.responsibilities = list(responsibilities)
        await self._session.flush()
        return _to_job(record)

    async def _ensure_user(self, user_id: uuid.UUID) -> None:
        if await self._session.get(UserRecord, user_id) is None:
            self._session.add(UserRecord(id=user_id))
            await self._session.flush()
