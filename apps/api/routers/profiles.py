"""Candidate profile HTTP endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field

from apps.api.dependencies import get_profile_service
from job_radar.profiles.domain import CandidateProfile, ProfileInput
from job_radar.profiles.service import CandidateProfileService

router = APIRouter(prefix="/profiles", tags=["profiles"])


class ProfileRequest(BaseModel):
    """Candidate profile fields accepted from the client."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    target_roles: list[str] = Field(min_length=1, max_length=10)
    target_cities: list[str] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=100)
    experience_keywords: list[str] = Field(default_factory=list, max_length=100)
    availability: str | None = Field(default=None, max_length=240)


class ProfileResponse(ProfileRequest):
    id: uuid.UUID


def _to_response(profile: CandidateProfile) -> ProfileResponse:
    return ProfileResponse(
        id=profile.id,
        user_id=profile.user_id,
        target_roles=list(profile.target_roles),
        target_cities=list(profile.target_cities),
        skills=list(profile.skills),
        experience_keywords=list(profile.experience_keywords),
        availability=profile.availability,
    )


@router.post("", response_model=ProfileResponse, status_code=status.HTTP_201_CREATED)
async def save_profile(
    request: ProfileRequest,
    service: Annotated[CandidateProfileService, Depends(get_profile_service)],
) -> ProfileResponse:
    profile = await service.save(
        ProfileInput(
            user_id=request.user_id,
            target_roles=tuple(request.target_roles),
            target_cities=tuple(request.target_cities),
            skills=tuple(request.skills),
            experience_keywords=tuple(request.experience_keywords),
            availability=request.availability,
        )
    )
    return _to_response(profile)


@router.get("", response_model=ProfileResponse)
async def get_profile(
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[CandidateProfileService, Depends(get_profile_service)],
) -> ProfileResponse:
    return _to_response(await service.get(user_id))
