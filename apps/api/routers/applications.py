"""Application draft and review endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field

from apps.api.dependencies import get_application_service
from job_radar.applications.domain import Application
from job_radar.applications.service import ApplicationService

router = APIRouter(prefix="/applications", tags=["applications"])


class PrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    job_id: uuid.UUID
    draft: dict[str, Any] = Field(default_factory=dict)


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID


class ApplicationResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID
    status: str
    draft: dict[str, Any]
    version: int
    deduplicated: bool = False


def _response(application: Application, deduplicated: bool = False) -> ApplicationResponse:
    return ApplicationResponse(
        id=application.id,
        user_id=application.user_id,
        job_id=application.job_id,
        status=application.status,
        draft=application.draft,
        version=application.version,
        deduplicated=deduplicated,
    )


@router.post("/prepare", response_model=ApplicationResponse, status_code=status.HTTP_201_CREATED)
async def prepare_application(
    request: PrepareRequest,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=200)],
    service: Annotated[ApplicationService, Depends(get_application_service)],
) -> ApplicationResponse:
    application, deduplicated = await service.prepare(
        request.user_id, request.job_id, request.draft, idempotency_key
    )
    return _response(application, deduplicated)


@router.get("", response_model=list[ApplicationResponse])
async def list_applications(
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[ApplicationService, Depends(get_application_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ApplicationResponse]:
    applications = await service.list_for_user(user_id, limit=limit, offset=offset)
    return [_response(application) for application in applications]


@router.get("/{application_id}", response_model=ApplicationResponse)
async def get_application(
    application_id: Annotated[uuid.UUID, Path()],
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[ApplicationService, Depends(get_application_service)],
) -> ApplicationResponse:
    return _response(await service.get(user_id, application_id))


@router.post("/{application_id}/approve", response_model=ApplicationResponse)
async def approve_application(
    application_id: Annotated[uuid.UUID, Path()],
    request: ApproveRequest,
    service: Annotated[ApplicationService, Depends(get_application_service)],
) -> ApplicationResponse:
    return _response(await service.approve(request.user_id, application_id))
