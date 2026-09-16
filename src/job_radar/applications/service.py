"""Application service for preparing and approving drafts."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from job_radar.applications.domain import Application
from job_radar.applications.repository import ApplicationRepository
from job_radar.db.uow import SqlAlchemyUnitOfWork

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]


class ApplicationService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    async def prepare(
        self,
        user_id: uuid.UUID,
        job_id: uuid.UUID,
        draft: dict[str, Any],
        idempotency_key: str,
    ) -> tuple[Application, bool]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await ApplicationRepository(uow.session).prepare(
                user_id, job_id, draft, idempotency_key
            )

    async def get(self, user_id: uuid.UUID, application_id: uuid.UUID) -> Application:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await ApplicationRepository(uow.session).get(user_id, application_id)

    async def list_for_user(
        self, user_id: uuid.UUID, limit: int = 100, offset: int = 0
    ) -> list[Application]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await ApplicationRepository(uow.session).list_for_user(
                user_id, limit=limit, offset=offset
            )

    async def approve(self, user_id: uuid.UUID, application_id: uuid.UUID) -> Application:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await ApplicationRepository(uow.session).approve(user_id, application_id)
