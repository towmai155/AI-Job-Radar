"""Seed the curated Phase 4 question bank into PostgreSQL."""

from __future__ import annotations

import asyncio

from job_radar.core.config import Settings
from job_radar.db.session import create_session_factory
from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.interviews.repository import InterviewRepository


async def main() -> None:
    settings = Settings()
    sessions = create_session_factory(settings.database_url)
    try:
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            assert uow.session is not None
            created, total = await InterviewRepository(uow.session).seed_questions()
        print(f"Seeded {created} interview questions; total={total}")
    finally:
        await sessions.dispose()


if __name__ == "__main__":
    asyncio.run(main())
