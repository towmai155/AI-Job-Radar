"""Generate and retrieve JD-aware deep analyses."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict

from apps.api.dependencies import get_job_analysis_service
from job_radar.job_analyses.domain import JobAnalysis, JobAnalysisContent
from job_radar.job_analyses.service import JobAnalysisService

router = APIRouter(prefix="/job-analyses", tags=["job-analyses"])


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID


class JobAnalysisResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID
    content: JobAnalysisContent
    version: int


def _response(analysis: JobAnalysis) -> JobAnalysisResponse:
    return JobAnalysisResponse(
        id=analysis.id,
        user_id=analysis.user_id,
        job_id=analysis.job_id,
        content=analysis.content,
        version=analysis.version,
    )


@router.get("", response_model=list[JobAnalysisResponse])
async def list_job_analyses(
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[JobAnalysisService, Depends(get_job_analysis_service)],
) -> list[JobAnalysisResponse]:
    return [_response(item) for item in await service.list_for_user(user_id)]


@router.post("/{job_id}/generate", response_model=JobAnalysisResponse)
async def generate_job_analysis(
    job_id: Annotated[uuid.UUID, Path()],
    request: GenerateRequest,
    service: Annotated[JobAnalysisService, Depends(get_job_analysis_service)],
) -> JobAnalysisResponse:
    return _response(await service.generate(request.user_id, job_id))
