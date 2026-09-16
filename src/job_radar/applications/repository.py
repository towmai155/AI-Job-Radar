"""PostgreSQL adapter for application drafts and state events."""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.applications.domain import Application, ApplicationStatus
from job_radar.db.models import ApplicationEventRecord, ApplicationRecord, JobRecord


def request_hash(job_id: uuid.UUID, draft: dict[str, Any]) -> str:
    payload = json.dumps(
        {"job_id": str(job_id), "draft": draft}, sort_keys=True, ensure_ascii=False
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _domain(record: ApplicationRecord) -> Application:
    return Application(
        id=record.id,
        user_id=record.user_id,
        job_id=record.job_id,
        status=ApplicationStatus(record.status),
        draft=dict(record.draft),
        version=record.version,
    )


class ApplicationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def prepare(
        self,
        user_id: uuid.UUID,
        job_id: uuid.UUID,
        draft: dict[str, Any],
        idempotency_key: str,
    ) -> tuple[Application, bool]:
        digest = request_hash(job_id, draft)
        existing = await self._session.execute(
            select(ApplicationRecord).where(
                ApplicationRecord.user_id == user_id,
                ApplicationRecord.idempotency_key == idempotency_key,
            )
        )
        record = existing.scalar_one_or_none()
        if record:
            if record.request_hash != digest:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="该幂等键已用于不同的投递请求。",
                )
            return _domain(record), True
        job = await self._session.execute(
            select(JobRecord.id).where(JobRecord.id == job_id, JobRecord.user_id == user_id)
        )
        if job.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="未找到该职位，或该职位不属于当前用户。",
            )
        record = ApplicationRecord(
            user_id=user_id,
            job_id=job_id,
            status=ApplicationStatus.DRAFT,
            draft=draft,
            idempotency_key=idempotency_key,
            request_hash=digest,
        )
        self._session.add(record)
        await self._session.flush()
        self._session.add(
            ApplicationEventRecord(
                application_id=record.id,
                from_status=None,
                to_status=ApplicationStatus.DRAFT,
                reason="APPLICATION_DRAFT_CREATED",
            )
        )
        return _domain(record), False

    async def get(self, user_id: uuid.UUID, application_id: uuid.UUID) -> Application:
        result = await self._session.execute(
            select(ApplicationRecord).where(
                ApplicationRecord.id == application_id, ApplicationRecord.user_id == user_id
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="未找到该投递草稿。",
            )
        return _domain(record)

    async def list_for_user(
        self, user_id: uuid.UUID, limit: int = 100, offset: int = 0
    ) -> list[Application]:
        result = await self._session.execute(
            select(ApplicationRecord)
            .where(ApplicationRecord.user_id == user_id)
            .order_by(ApplicationRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return [_domain(record) for record in result.scalars()]

    async def approve(self, user_id: uuid.UUID, application_id: uuid.UUID) -> Application:
        result = await self._session.execute(
            select(ApplicationRecord)
            .where(ApplicationRecord.id == application_id, ApplicationRecord.user_id == user_id)
            .with_for_update()
        )
        record = result.scalar_one_or_none()
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="未找到该投递草稿。",
            )
        if ApplicationStatus(record.status) != ApplicationStatus.DRAFT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="该投递草稿已经处理，不能重复批准。",
            )
        await self.transition(record, ApplicationStatus.APPROVED, "USER_APPROVED_DRAFT")
        return _domain(record)

    async def transition(
        self, record: ApplicationRecord, target: ApplicationStatus, reason: str
    ) -> None:
        current = ApplicationStatus(record.status)
        record.status = target
        record.version += 1
        self._session.add(
            ApplicationEventRecord(
                application_id=record.id,
                from_status=current,
                to_status=target,
                reason=reason,
            )
        )
        await self._session.flush()
