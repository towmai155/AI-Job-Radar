"""Job import and listing HTTP endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field

from apps.api.dependencies import get_job_service
from job_radar.jobs.domain import Job, JobInput
from job_radar.jobs.service import JobService

router = APIRouter(prefix="/jobs", tags=["jobs"])


class JobImportRequest(BaseModel):
    """A JD supplied by the current user; no crawler is involved in Phase 1."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    company: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=1, max_length=240)
    city: str | None = Field(default=None, max_length=120)
    source_url: str | None = Field(default=None, max_length=2048)
    source_kind: Literal["manual", "user_import", "demo", "browser_extension"] = "manual"
    raw_text: str = Field(min_length=20, max_length=40_000)
    requirements: list[str] = Field(default_factory=list, max_length=100)
    responsibilities: list[str] = Field(default_factory=list, max_length=100)


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    company: str
    title: str
    city: str | None
    source_url: str | None
    source_kind: str
    requirements: list[str]
    responsibilities: list[str]


class JobImportResponse(BaseModel):
    job: JobResponse
    deduplicated: bool


class JobDetailResponse(JobResponse):
    raw_text: str


def _job_response(job: Job) -> JobResponse:
    return JobResponse(
        id=job.id,
        user_id=job.user_id,
        company=job.company,
        title=job.title,
        city=job.city,
        source_url=job.source_url,
        source_kind=job.source_kind,
        requirements=list(job.requirements),
        responsibilities=list(job.responsibilities),
    )


@router.post("/import", response_model=JobImportResponse, status_code=status.HTTP_201_CREATED)
async def import_job(
    request: JobImportRequest,
    service: Annotated[JobService, Depends(get_job_service)],
) -> JobImportResponse:
    if request.requirements or request.responsibilities:
        requirements = tuple(request.requirements)
        responsibilities = tuple(request.responsibilities)
    else:
        requirements, responsibilities = await service.extract_job_fields(request.raw_text)
    job, deduplicated = await service.import_job(
        JobInput(
            user_id=request.user_id,
            company=request.company,
            title=request.title,
            city=request.city,
            source_url=request.source_url,
            source_kind=request.source_kind,
            raw_text=request.raw_text,
            requirements=requirements,
            responsibilities=responsibilities,
        )
    )
    return JobImportResponse(job=_job_response(job), deduplicated=deduplicated)


@router.get("", response_model=list[JobResponse])
async def list_jobs(
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[JobService, Depends(get_job_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    city: str | None = None,
    query: str | None = None,
) -> list[JobResponse]:
    jobs = await service.list_jobs(user_id, limit=limit, offset=offset, city=city, query=query)
    return [_job_response(job) for job in jobs]


@router.get("/{job_id}", response_model=JobDetailResponse)
async def get_job(
    job_id: Annotated[uuid.UUID, Path()],
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[JobService, Depends(get_job_service)],
) -> JobDetailResponse:
    job = await service.get_job(user_id, job_id)
    return JobDetailResponse(**_job_response(job).model_dump(), raw_text=job.raw_text)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_job(
    job_id: Annotated[uuid.UUID, Path()],
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[JobService, Depends(get_job_service)],
) -> None:
    await service.delete_job(user_id, job_id)


@router.post("/{job_id}/extract-fields", response_model=JobResponse)
async def refresh_job_fields(
    job_id: Annotated[uuid.UUID, Path()],
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[JobService, Depends(get_job_service)],
) -> JobResponse:
    return _job_response(await service.refresh_extracted_fields(user_id, job_id))
