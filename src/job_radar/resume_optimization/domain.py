"""Validated output for a non-persistent resume optimization run."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResumeRewriteSuggestion(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    section: str = Field(min_length=1, max_length=200)
    original: str = Field(min_length=1, max_length=2000)
    issue: str = Field(min_length=1, max_length=1000)
    suggested: str = Field(min_length=1, max_length=2000)
    matched_requirement: str = Field(min_length=1, max_length=1000)
    evidence: list[str] = Field(default_factory=list, max_length=6)
    needs_confirmation: Literal[True] = True


class ResumeOptimizationContent(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    summary: str = Field(min_length=1, max_length=2000)
    covered_requirements: list[str] = Field(default_factory=list, max_length=10)
    missing_evidence: list[str] = Field(default_factory=list, max_length=10)
    suggestions: list[ResumeRewriteSuggestion] = Field(default_factory=list, max_length=12)
    warnings: list[str] = Field(default_factory=list, max_length=8)


class ResumeOptimizationResult(BaseModel):
    user_id: uuid.UUID
    resume_document_id: uuid.UUID
    job_id: uuid.UUID
    content: ResumeOptimizationContent
    persisted: Literal[False] = False
