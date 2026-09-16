"""Async SQLAlchemy session factory kept behind an application-owned adapter."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


@dataclass(frozen=True)
class SessionFactory:
    """Owns an engine without opening a connection at import time."""

    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]

    async def dispose(self) -> None:
        await self.engine.dispose()


def create_session_factory(database_url: str) -> SessionFactory:
    """Create the reusable SQLAlchemy engine and async session factory."""
    engine = create_async_engine(database_url, pool_pre_ping=True)
    return SessionFactory(
        engine=engine, sessions=async_sessionmaker(engine, expire_on_commit=False)
    )
