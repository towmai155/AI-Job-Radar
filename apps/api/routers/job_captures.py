"""Browser extension capture and recommendation endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from apps.api.dependencies import get_job_capture_service, get_job_field_ocr
from job_radar.job_captures.domain import CapturedJob, CaptureInput
from job_radar.job_captures.ocr import FieldOcrError, JobFieldOcr, OcrField
from job_radar.job_captures.service import JobCaptureService

router = APIRouter(prefix="/job-captures", tags=["job-captures"])
CaptureStatus = Literal["captured", "recommended", "contacted", "ignored"]


class JobCaptureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    source_site: str = Field(default="browser", min_length=1, max_length=40)
    company: str = Field(min_length=1, max_length=240)
    job_title: str = Field(min_length=1, max_length=240)
    salary: str | None = Field(default=None, max_length=120)
    location: str | None = Field(default=None, max_length=120)
    job_url: str | None = Field(default=None, max_length=2048)
    captured_page_url: str | None = Field(default=None, max_length=2048)
    job_description: str = Field(min_length=20, max_length=40_000)
    raw_job_text: str | None = Field(default=None, max_length=60_000)
    job_tags: list[str] = Field(default_factory=list, max_length=40)
    hr_name: str | None = Field(default=None, max_length=120)
    hr_status: str | None = Field(default=None, max_length=120)
    card_index: int | None = Field(default=None, ge=0)
    job_unique_key: str | None = Field(default=None, max_length=240)
    scan_session_id: str | None = Field(default=None, max_length=100)


class JobCaptureResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID | None
    source_site: str
    company: str
    job_title: str
    salary: str | None
    location: str | None
    job_url: str | None
    captured_page_url: str | None
    job_description: str
    job_tags: list[str]
    hr_name: str | None
    hr_status: str | None
    hr_active_score: int | None
    match_score: int
    score_breakdown: dict[str, object]
    score_level: str
    recommendation: str
    composite_score: int
    card_index: int | None
    job_unique_key: str
    scan_session_id: str | None
    status: CaptureStatus
    created_at: datetime
    updated_at: datetime


class CaptureResult(BaseModel):
    capture: JobCaptureResponse
    deduplicated: bool


class CaptureStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    status: CaptureStatus


class FieldOcrRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    field: OcrField
    image_base64: str = Field(min_length=20, max_length=1_250_000)


class FieldOcrResponse(BaseModel):
    value: str
    source: Literal["ocr"] = "ocr"


def _response(capture: CapturedJob) -> JobCaptureResponse:
    return JobCaptureResponse(
        id=capture.id,
        user_id=capture.user_id,
        job_id=capture.job_id,
        source_site=capture.source_site,
        company=capture.company,
        job_title=capture.job_title,
        salary=capture.salary,
        location=capture.location,
        job_url=capture.job_url,
        captured_page_url=capture.captured_page_url,
        job_description=capture.job_description,
        job_tags=list(capture.job_tags),
        hr_name=capture.hr_name,
        hr_status=capture.hr_status,
        hr_active_score=capture.hr_active_score,
        match_score=capture.match_score,
        score_breakdown=capture.score_breakdown,
        score_level=capture.score_level,
        recommendation=capture.recommendation,
        composite_score=capture.composite_score,
        card_index=capture.card_index,
        job_unique_key=capture.job_unique_key,
        scan_session_id=capture.scan_session_id,
        status=capture.status,
        created_at=capture.created_at,
        updated_at=capture.updated_at,
    )


@router.post("/capture", response_model=CaptureResult, status_code=status.HTTP_201_CREATED)
async def capture_job(
    request: JobCaptureRequest,
    service: Annotated[JobCaptureService, Depends(get_job_capture_service)],
) -> CaptureResult:
    capture, deduplicated = await service.capture(
        CaptureInput(
            user_id=request.user_id,
            source_site=request.source_site,
            company=request.company,
            job_title=request.job_title,
            salary=request.salary,
            location=request.location,
            job_url=request.job_url,
            captured_page_url=request.captured_page_url,
            job_description=request.job_description,
            raw_job_text=request.raw_job_text or request.job_description,
            job_tags=tuple(request.job_tags),
            hr_name=request.hr_name,
            hr_status=request.hr_status,
            card_index=request.card_index,
            job_unique_key=request.job_unique_key,
            scan_session_id=request.scan_session_id,
        )
    )
    return CaptureResult(capture=_response(capture), deduplicated=deduplicated)


@router.post("/ocr-field", response_model=FieldOcrResponse)
async def extract_ocr_field(
    request: FieldOcrRequest,
    ocr: Annotated[JobFieldOcr, Depends(get_job_field_ocr)],
) -> FieldOcrResponse:
    try:
        value = await run_in_threadpool(
            ocr.extract, field=request.field, image_base64=request.image_base64
        )
    except FieldOcrError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return FieldOcrResponse(value=value)


@router.get("", response_model=list[JobCaptureResponse])
async def list_captures(
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[JobCaptureService, Depends(get_job_capture_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    minimum_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    status_filter: CaptureStatus | None = None,
    query: str | None = None,
    sort_by: Literal["composite_score", "match_score"] = "composite_score",
) -> list[JobCaptureResponse]:
    captures = await service.list_captures(
        user_id,
        limit=limit,
        offset=offset,
        minimum_score=minimum_score,
        status_filter=status_filter,
        query=query,
        sort_by=sort_by,
    )
    return [_response(capture) for capture in captures]


@router.post("/{capture_id}/status", response_model=JobCaptureResponse)
async def update_capture_status(
    capture_id: Annotated[uuid.UUID, Path()],
    request: CaptureStatusRequest,
    service: Annotated[JobCaptureService, Depends(get_job_capture_service)],
) -> JobCaptureResponse:
    return _response(await service.update_status(request.user_id, capture_id, request.status))


@router.delete("/{capture_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_capture(
    capture_id: Annotated[uuid.UUID, Path()],
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[JobCaptureService, Depends(get_job_capture_service)],
) -> None:
    await service.delete_capture(user_id, capture_id)
