"""Database-independent interview DTOs and scoring contracts."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class InterviewStatus(StrEnum):
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"


class InterviewMode(StrEnum):
    """How the next interview question is selected."""

    CURATED = "curated"
    HYBRID = "hybrid"


@dataclass(frozen=True)
class InterviewQuestion:
    id: uuid.UUID
    category: str
    question: str
    difficulty: str
    skills: tuple[str, ...]
    reference_points: tuple[str, ...]
    follow_ups: tuple[str, ...]


@dataclass(frozen=True)
class DimensionScores:
    technical: float
    communication: float
    evidence: float
    job_fit: float


@dataclass(frozen=True)
class InterviewTurn:
    id: uuid.UUID
    session_id: uuid.UUID
    question_id: uuid.UUID
    position: int
    depth: int
    prompt: str
    answer: str | None
    scores: DimensionScores | None
    total_score: int | None
    feedback: str | None
    strengths: tuple[str, ...]
    gaps: tuple[str, ...]
    evidence_chunk_ids: tuple[uuid.UUID, ...]


@dataclass(frozen=True)
class InterviewSession:
    id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID | None
    target_role: str
    mode: InterviewMode
    status: InterviewStatus
    max_questions: int
    base_question_count: int
    current_turn_id: uuid.UUID | None
    asked_question_ids: tuple[uuid.UUID, ...]
    turns: tuple[InterviewTurn, ...]
    created_at: datetime


@dataclass(frozen=True)
class InterviewReport:
    session_id: uuid.UUID
    total_score: int
    dimension_scores: DimensionScores
    strengths: tuple[str, ...]
    gaps: tuple[str, ...]
    weak_categories: tuple[str, ...]
    summary: str
    evidence_chunk_ids: tuple[uuid.UUID, ...]


@dataclass(frozen=True)
class AnswerOutcome:
    session: InterviewSession
    scored_turn: InterviewTurn
    next_prompt: str | None
    report: InterviewReport | None
