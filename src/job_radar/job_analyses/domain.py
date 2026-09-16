"""Validated deep-analysis output and persisted aggregate."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field


class JobAnalysisContent(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    summary: str = Field(min_length=1, max_length=2000)
    matched_strengths: list[str] = Field(default_factory=list, max_length=8)
    skill_gaps: list[str] = Field(default_factory=list, max_length=8)
    resume_suggestions: list[str] = Field(default_factory=list, max_length=8)
    self_introduction: str = Field(min_length=1, max_length=3000)
    project_pitch: list[str] = Field(default_factory=list, max_length=8)
    interview_focus: list[str] = Field(default_factory=list, max_length=8)


@dataclass(frozen=True)
class JobAnalysis:
    id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID
    content: JobAnalysisContent
    version: int
