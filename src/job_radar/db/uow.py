"""Transaction boundary for application services."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.db.session import SessionFactory


class SqlAlchemyUnitOfWork:
    """Commits successful service commands and rolls back failures."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory
        self.session: AsyncSession | None = None

    async def __aenter__(self) -> SqlAlchemyUnitOfWork:
        self.session = self._session_factory.sessions()
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if self.session is None:
            return
        try:
            if exc_type is None:
                await self.session.commit()
            else:
                await self.session.rollback()
        finally:
            await self.session.close()
