"""Database-independent browser capture DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class CaptureInput:
    user_id: uuid.UUID
    source_site: str
    company: str
    job_title: str
    salary: str | None
    location: str | None
    job_url: str | None
    captured_page_url: str | None
    job_description: str
    raw_job_text: str
    job_tags: tuple[str, ...]
    hr_name: str | None
    hr_status: str | None
    card_index: int | None
    job_unique_key: str | None
    scan_session_id: str | None


@dataclass(frozen=True)
class CaptureScore:
    match_score: int
    composite_score: int
    score_level: str
    recommendation: str
    breakdown: dict[str, Any]


@dataclass(frozen=True)
class CapturedJob:
    id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID | None
    source_site: str
    company: str
    job_title: str
    salary: str | None
    location: str | None
    job_url: str | None
    captured_page_url: str | None
    job_description: str
    job_tags: tuple[str, ...]
    hr_name: str | None
    hr_status: str | None
    hr_active_score: int | None
    match_score: int
    score_breakdown: dict[str, Any]
    score_level: str
    recommendation: str
    composite_score: int
    card_index: int | None
    job_unique_key: str
    scan_session_id: str | None
    status: str
    created_at: datetime
    updated_at: datetime
