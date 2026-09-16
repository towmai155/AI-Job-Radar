"""Readiness checks for the infrastructure adapters."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from job_radar.core.config import Settings


@dataclass(frozen=True)
class DependencyHealth:
    database: str

    @property
    def ready(self) -> bool:
        return self.database == "ok"

    def as_response(self) -> dict[str, str | dict[str, str]]:
        status = "ok" if self.ready else "unavailable"
        return {"status": status, "dependencies": {"database": self.database}}


async def _check_database(database_url: str) -> str:
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception:
        return "unavailable"
    finally:
        await engine.dispose()
    return "ok"


async def check_dependencies(settings: Settings) -> DependencyHealth:
    """Check dependencies lazily so importing the API never requires Docker."""
    database = await _check_database(settings.database_url)
    return DependencyHealth(database=database)
