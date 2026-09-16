"""Database-independent records for an interview-preparation Agent run."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class InterviewPrepRun:
    id: uuid.UUID
    user_id: uuid.UUID
    conversation_id: uuid.UUID
    status: str
    state: dict[str, object]
    created_at: datetime
    updated_at: datetime
