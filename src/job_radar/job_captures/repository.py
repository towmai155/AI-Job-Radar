"""Persistence adapter for browser-captured job ranking snapshots."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.db.models import JobCaptureRecord, JobRecord
from job_radar.job_captures.domain import CapturedJob, CaptureInput, CaptureScore


def _to_domain(record: JobCaptureRecord) -> CapturedJob:
    return CapturedJob(
        id=record.id,
        user_id=record.user_id,
        job_id=record.job_id,
        source_site=record.source_site,
        company=record.company,
        job_title=record.job_title,
        salary=record.salary,
        location=record.location,
        job_url=record.job_url,
        captured_page_url=record.captured_page_url,
        job_description=record.job_description,
        job_tags=tuple(record.job_tags),
        hr_name=record.hr_name,
        hr_status=record.hr_status,
        hr_active_score=record.hr_active_score,
        match_score=record.match_score,
        score_breakdown=dict(record.score_breakdown),
        score_level=record.score_level,
        recommendation=record.recommendation,
        composite_score=record.composite_score,
        card_index=record.card_index,
        job_unique_key=record.job_unique_key,
        scan_session_id=record.scan_session_id,
        status=record.status,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


class JobCaptureRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert(
        self,
        capture: CaptureInput,
        *,
        job_id: uuid.UUID,
        job_unique_key: str,
        clean_description: str,
        tags: tuple[str, ...],
        hr_active_score: int | None,
        score: CaptureScore,
    ) -> tuple[CapturedJob, bool]:
        result = await self._session.execute(
            select(JobCaptureRecord).where(
                JobCaptureRecord.user_id == capture.user_id,
                JobCaptureRecord.job_unique_key == job_unique_key,
            )
        )
        record = result.scalar_one_or_none()
        deduplicated = record is not None
        if record is None:
            record = JobCaptureRecord(
                user_id=capture.user_id,
                job_unique_key=job_unique_key,
            )
            self._session.add(record)
        record.job_id = job_id
        record.source_site = capture.source_site
        record.company = capture.company
        record.job_title = capture.job_title
        record.salary = capture.salary
        record.location = capture.location
        record.job_url = capture.job_url
        record.captured_page_url = capture.captured_page_url
        record.job_description = clean_description
        record.raw_job_text = capture.raw_job_text
        record.job_tags = list(tags)
        record.hr_name = capture.hr_name
        record.hr_status = capture.hr_status
        record.hr_active_score = hr_active_score
        record.match_score = score.match_score
        record.score_breakdown = score.breakdown
        record.score_level = score.score_level
        record.recommendation = score.recommendation
        record.composite_score = score.composite_score
        record.card_index = capture.card_index
        record.scan_session_id = capture.scan_session_id
        if not deduplicated:
            record.status = "recommended" if score.composite_score >= 70 else "captured"
        await self._session.flush()
        await self._session.refresh(record)
        return _to_domain(record), deduplicated

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
        minimum_score: int | None,
        status: str | None,
        query: str | None,
        sort_by: str,
    ) -> list[CapturedJob]:
        order_column = (
            JobCaptureRecord.match_score
            if sort_by == "match_score"
            else JobCaptureRecord.composite_score
        )
        statement = select(JobCaptureRecord).where(JobCaptureRecord.user_id == user_id)
        if minimum_score is not None:
            statement = statement.where(order_column >= minimum_score)
        if status:
            statement = statement.where(JobCaptureRecord.status == status)
        if query:
            pattern = f"%{query.strip()}%"
            statement = statement.where(
                JobCaptureRecord.job_title.ilike(pattern)
                | JobCaptureRecord.company.ilike(pattern)
            )
        result = await self._session.execute(
            statement.order_by(order_column.desc(), JobCaptureRecord.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return [_to_domain(record) for record in result.scalars().all()]

    async def update_status(
        self, user_id: uuid.UUID, capture_id: uuid.UUID, status: str
    ) -> CapturedJob | None:
        result = await self._session.execute(
            select(JobCaptureRecord).where(
                JobCaptureRecord.user_id == user_id,
                JobCaptureRecord.id == capture_id,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None
        record.status = status
        await self._session.flush()
        await self._session.refresh(record)
        return _to_domain(record)

    async def delete_for_user(self, user_id: uuid.UUID, capture_id: uuid.UUID) -> bool:
        """Delete the radar snapshot and its unshared browser-created job."""
        result = await self._session.execute(
            select(JobCaptureRecord).where(
                JobCaptureRecord.user_id == user_id,
                JobCaptureRecord.id == capture_id,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return False
        job_id = record.job_id
        await self._session.delete(record)
        await self._session.flush()
        if job_id is None:
            return True
        still_referenced = await self._session.scalar(
            select(JobCaptureRecord.id)
            .where(JobCaptureRecord.user_id == user_id, JobCaptureRecord.job_id == job_id)
            .limit(1)
        )
        if still_referenced is None:
            await self._session.execute(
                delete(JobRecord).where(
                    JobRecord.user_id == user_id,
                    JobRecord.id == job_id,
                    JobRecord.source_kind == "browser_extension",
                )
            )
        return True
