"""Application service for candidate profiles."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import HTTPException, status

from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.profiles.domain import CandidateProfile, ProfileInput
from job_radar.profiles.repository import CandidateProfileRepository

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]


class CandidateProfileService:
    """Coordinates profile writes under one transaction."""

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    async def save(self, profile: ProfileInput) -> CandidateProfile:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await CandidateProfileRepository(uow.session).upsert(profile)

    async def get(self, user_id: uuid.UUID) -> CandidateProfile:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            profile = await CandidateProfileRepository(uow.session).get_for_user(user_id)
            if profile is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="未找到该用户的候选人画像。",
                )
            return profile
