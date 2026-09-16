"""SQLAlchemy metadata owned by AI Job Radar."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base for future ORM models; routes never depend on these models directly."""
