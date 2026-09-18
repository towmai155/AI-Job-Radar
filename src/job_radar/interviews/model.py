"""Validated model payloads used by interview evaluation and reporting."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GeneratedQuestionPayload(BaseModel):
    """Strict contract for one model-generated interviewer question."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=8, max_length=1000)
    category: str = Field(min_length=1, max_length=80)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    skills: list[str] = Field(default_factory=list, max_length=8)
    reference_points: list[str] = Field(default_factory=list, max_length=8)
    follow_ups: list[str] = Field(default_factory=list, max_length=3)


class EvaluationPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relevance: float = Field(ge=0, le=10)
    is_off_topic: bool = False
    technical: float = Field(ge=0, le=10)
    communication: float = Field(ge=0, le=10)
    evidence: float = Field(ge=0, le=10)
    job_fit: float = Field(ge=0, le=10)
    feedback: str = Field(min_length=1, max_length=1000)
    strengths: list[str] = Field(default_factory=list, max_length=5)
    gaps: list[str] = Field(default_factory=list, max_length=5)
    should_follow_up: bool = False
    follow_up: str | None = Field(default=None, max_length=500)


class ReportPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(min_length=1, max_length=2000)
