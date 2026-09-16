"""Candidate profile persistence adapter."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.db.models import CandidateProfileRecord, UserRecord
from job_radar.profiles.domain import CandidateProfile, ProfileInput


def _to_domain(record: CandidateProfileRecord) -> CandidateProfile:
    return CandidateProfile(
        id=record.id,
        user_id=record.user_id,
        target_roles=tuple(record.target_roles),
        target_cities=tuple(record.target_cities),
        skills=tuple(record.skills),
        experience_keywords=tuple(record.experience_keywords),
        availability=record.availability,
    )


class CandidateProfileRepository:
    """Maps profile aggregates to PostgreSQL records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_for_user(self, user_id: uuid.UUID) -> CandidateProfile | None:
        result = await self._session.execute(
            select(CandidateProfileRecord).where(CandidateProfileRecord.user_id == user_id)
        )
        record = result.scalar_one_or_none()
        return _to_domain(record) if record else None

    async def upsert(self, profile: ProfileInput) -> CandidateProfile:
        await self._ensure_user(profile.user_id)
        result = await self._session.execute(
            select(CandidateProfileRecord).where(CandidateProfileRecord.user_id == profile.user_id)
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = CandidateProfileRecord(user_id=profile.user_id)
            self._session.add(record)
        record.target_roles = list(profile.target_roles)
        record.target_cities = list(profile.target_cities)
        record.skills = list(profile.skills)
        record.experience_keywords = list(profile.experience_keywords)
        record.availability = profile.availability
        await self._session.flush()
        return _to_domain(record)

    async def _ensure_user(self, user_id: uuid.UUID) -> None:
        if await self._session.get(UserRecord, user_id) is None:
            self._session.add(UserRecord(id=user_id))
            await self._session.flush()
