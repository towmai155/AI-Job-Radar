"""Ephemeral JD-specific resume optimization endpoint."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from apps.api.dependencies import get_resume_optimization_service
from job_radar.resume_optimization.domain import ResumeOptimizationResult
from job_radar.resume_optimization.service import ResumeOptimizationService

router = APIRouter(prefix="/resume-optimization", tags=["resume-optimization"])


class ResumeOptimizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    resume_document_id: uuid.UUID
    job_id: uuid.UUID


@router.post("/generate", response_model=ResumeOptimizationResult)
async def generate_resume_optimization(
    request: ResumeOptimizationRequest,
    service: Annotated[ResumeOptimizationService, Depends(get_resume_optimization_service)],
) -> ResumeOptimizationResult:
    return await service.generate(
        request.user_id,
        request.resume_document_id,
        request.job_id,
    )
