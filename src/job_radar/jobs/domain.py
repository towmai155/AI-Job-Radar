"""Database-independent job DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class JobInput:
    user_id: uuid.UUID
    company: str
    title: str
    city: str | None
    source_url: str | None
    source_kind: str
    raw_text: str
    requirements: tuple[str, ...]
    responsibilities: tuple[str, ...]


@dataclass(frozen=True)
class Job:
    id: uuid.UUID
    user_id: uuid.UUID
    company: str
    title: str
    city: str | None
    source_url: str | None
    source_kind: str
    raw_text: str
    requirements: tuple[str, ...]
    responsibilities: tuple[str, ...]
