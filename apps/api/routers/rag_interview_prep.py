"""Resumable interview-preparation Agent endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from apps.api.dependencies import get_interview_prep_service
from apps.api.routers.rag_contracts import (
    InterviewPrepResponse,
    InterviewPrepResumeRequest,
    InterviewPrepStartRequest,
)
from job_radar.interview_prep.service import InterviewPrepResult, InterviewPrepService

router = APIRouter(prefix="/interview-prep")


def response(result: InterviewPrepResult) -> InterviewPrepResponse:
    return InterviewPrepResponse(
        agent_run_id=result.run_id,
        conversation_id=result.conversation_id,
        message_id=result.message_id,
        status=result.status,
        answer=result.answer,
        pending_question=result.pending_question,
        citations=result.citations,
        tools_used=result.tools_used,
        tool_call_count=result.tool_call_count,
        issues=result.issues,
    )


@router.post("/start", response_model=InterviewPrepResponse, status_code=status.HTTP_201_CREATED)
async def start(
    request: InterviewPrepStartRequest,
    service: Annotated[InterviewPrepService, Depends(get_interview_prep_service)],
) -> InterviewPrepResponse:
    return response(await service.start(request.user_id, request.goal, request.conversation_id))


@router.post("/{agent_run_id}/resume", response_model=InterviewPrepResponse)
async def resume(
    agent_run_id: uuid.UUID,
    request: InterviewPrepResumeRequest,
    service: Annotated[InterviewPrepService, Depends(get_interview_prep_service)],
) -> InterviewPrepResponse:
    return response(
        await service.resume(request.user_id, agent_run_id, request.answer, request.reply_token)
    )


@router.get("/waiting", response_model=InterviewPrepResponse | None)
async def waiting(
    user_id: Annotated[uuid.UUID, Query()],
    conversation_id: Annotated[uuid.UUID, Query()],
    service: Annotated[InterviewPrepService, Depends(get_interview_prep_service)],
) -> InterviewPrepResponse | None:
    result = await service.waiting_for_conversation(user_id, conversation_id)
    return response(result) if result else None
