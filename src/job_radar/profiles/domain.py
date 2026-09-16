"""Database-independent candidate profile DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class CandidateProfile:
    id: uuid.UUID
    user_id: uuid.UUID
    target_roles: tuple[str, ...]
    target_cities: tuple[str, ...]
    skills: tuple[str, ...]
    experience_keywords: tuple[str, ...]
    availability: str | None


@dataclass(frozen=True)
class ProfileInput:
    user_id: uuid.UUID
    target_roles: tuple[str, ...]
    target_cities: tuple[str, ...]
    skills: tuple[str, ...]
    experience_keywords: tuple[str, ...]
    availability: str | None
