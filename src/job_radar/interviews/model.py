"""Validated model payloads used by interview evaluation and reporting."""
from pydantic import BaseModel, ConfigDict, Field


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
