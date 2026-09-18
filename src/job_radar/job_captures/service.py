"""Capture, score and persist jobs supplied by the browser extension."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import HTTPException, status

from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.job_captures.domain import CapturedJob, CaptureInput
from job_radar.job_captures.parser import (
    clean_text,
    hr_activity_score,
    normalized_tags,
    stable_job_key,
)
from job_radar.job_captures.repository import JobCaptureRepository
from job_radar.job_captures.scoring import score_capture
from job_radar.jobs.domain import JobInput
from job_radar.jobs.normalization import extract_responsibilities
from job_radar.jobs.repository import JobRepository
from job_radar.profiles.repository import CandidateProfileRepository

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]


class JobCaptureService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    async def capture(self, capture: CaptureInput) -> tuple[CapturedJob, bool]:
        clean_description = clean_text(capture.job_description)
        tags = normalized_tags(capture)
        activity_score = hr_activity_score(capture.hr_status)
        unique_key = stable_job_key(capture)
        async with self._uow_factory() as uow:
            assert uow.session is not None
            profile = await CandidateProfileRepository(uow.session).get_for_user(capture.user_id)
            if profile is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="请先在设置中完善候选人资料，再进行岗位评分。",
                )
            score = score_capture(
                profile,
                title=capture.job_title,
                location=capture.location,
                description=clean_description,
                tags=tags,
                hr_score=activity_score,
            )
            job, _ = await JobRepository(uow.session).save_or_get_duplicate(
                JobInput(
                    user_id=capture.user_id,
                    company=capture.company,
                    title=capture.job_title,
                    city=capture.location,
                    source_url=capture.job_url,
                    source_kind="browser_extension",
                    raw_text=clean_description,
                    requirements=tags,
                    responsibilities=extract_responsibilities(clean_description),
                )
            )
            return await JobCaptureRepository(uow.session).upsert(
                capture,
                job_id=job.id,
                job_unique_key=unique_key,
                clean_description=clean_description,
                tags=tags,
                hr_active_score=activity_score,
                score=score,
            )

    async def list_captures(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
        minimum_score: int | None,
        status_filter: str | None,
        query: str | None,
        sort_by: str,
    ) -> list[CapturedJob]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await JobCaptureRepository(uow.session).list_for_user(
                user_id,
                limit=limit,
                offset=offset,
                minimum_score=minimum_score,
                status=status_filter,
                query=query,
                sort_by=sort_by,
            )

    async def update_status(
        self, user_id: uuid.UUID, capture_id: uuid.UUID, capture_status: str
    ) -> CapturedJob:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            capture = await JobCaptureRepository(uow.session).update_status(
                user_id, capture_id, capture_status
            )
            if capture is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="未找到该岗位捕获记录。",
                )
            return capture

    async def delete_capture(self, user_id: uuid.UUID, capture_id: uuid.UUID) -> None:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            deleted = await JobCaptureRepository(uow.session).delete_for_user(user_id, capture_id)
            if not deleted:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="未找到该岗位捕获记录。",
                )
