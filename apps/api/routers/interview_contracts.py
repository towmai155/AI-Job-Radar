"""Pydantic contracts for mock interview HTTP endpoints."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field

from job_radar.interviews.domain import InterviewMode


class SeedResponse(BaseModel):
    created: int
    total: int


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    job_id: uuid.UUID | None = None
    target_role: str | None = Field(default=None, min_length=1, max_length=240)
    mode: InterviewMode = InterviewMode.HYBRID
    max_questions: int = Field(default=5, ge=1, le=10)


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    request_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    answer: str = Field(min_length=1, max_length=10_000)


class CompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID


class DimensionResponse(BaseModel):
    technical: float = Field(ge=0, le=10)
    communication: float = Field(ge=0, le=10)
    evidence: float = Field(ge=0, le=10)
    job_fit: float = Field(ge=0, le=10)


class TurnResponse(BaseModel):
    id: uuid.UUID
    question_id: uuid.UUID
    position: int
    depth: int
    prompt: str
    answer: str | None
    scores: DimensionResponse | None
    total_score: int | None
    feedback: str | None
    strengths: list[str]
    gaps: list[str]
    evidence_chunk_ids: list[uuid.UUID]


class SessionResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID | None
    target_role: str
    mode: InterviewMode
    status: str
    max_questions: int
    base_question_count: int
    current_turn_id: uuid.UUID | None
    current_prompt: str | None
    turns: list[TurnResponse]


class ReportResponse(BaseModel):
    session_id: uuid.UUID
    total_score: int = Field(ge=0, le=100)
    dimension_scores: DimensionResponse
    strengths: list[str]
    gaps: list[str]
    weak_categories: list[str]
    summary: str
    evidence_chunk_ids: list[uuid.UUID]


class AnswerResponse(BaseModel):
    session: SessionResponse
    scored_turn: TurnResponse
    next_prompt: str | None
    report: ReportResponse | None
