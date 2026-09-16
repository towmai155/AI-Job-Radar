"""PostgreSQL persistence for the smallest resumable Agent state."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.db.models import InterviewPrepRunRecord
from job_radar.interview_prep.domain import InterviewPrepRun


def _run(record: InterviewPrepRunRecord) -> InterviewPrepRun:
    return InterviewPrepRun(
        record.id,
        record.user_id,
        record.conversation_id,
        record.status,
        record.state,
        record.created_at,
        record.updated_at,
    )


class InterviewPrepRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        status: str,
        state: dict[str, object],
    ) -> InterviewPrepRun:
        record = InterviewPrepRunRecord(
            user_id=user_id,
            conversation_id=conversation_id,
            status=status,
            state=state,
        )
        self._session.add(record)
        await self._session.flush()
        return _run(record)

    async def get_for_user(self, user_id: uuid.UUID, run_id: uuid.UUID) -> InterviewPrepRun | None:
        result = await self._session.execute(
            select(InterviewPrepRunRecord).where(
                InterviewPrepRunRecord.id == run_id, InterviewPrepRunRecord.user_id == user_id
            )
        )
        record = result.scalar_one_or_none()
        return _run(record) if record else None

    async def get_waiting_for_conversation(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> InterviewPrepRun | None:
        result = await self._session.execute(
            select(InterviewPrepRunRecord)
            .where(
                InterviewPrepRunRecord.user_id == user_id,
                InterviewPrepRunRecord.conversation_id == conversation_id,
                InterviewPrepRunRecord.status == "waiting_user",
            )
            .order_by(InterviewPrepRunRecord.updated_at.desc())
            .limit(1)
        )
        record = result.scalar_one_or_none()
        return _run(record) if record else None

    async def update(
        self, run_id: uuid.UUID, status: str, state: dict[str, object]
    ) -> InterviewPrepRun:
        record = await self._session.get(InterviewPrepRunRecord, run_id)
        if record is None:
            raise RuntimeError("INTERVIEW_PREP_RUN_NOT_FOUND")
        record.status = status
        record.state = state
        await self._session.flush()
        await self._session.refresh(record)
        return _run(record)
