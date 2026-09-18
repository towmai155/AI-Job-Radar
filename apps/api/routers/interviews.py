"""Mock interview HTTP endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from apps.api.dependencies import get_interview_service
from apps.api.routers.interview_contracts import (
    AnswerRequest,
    AnswerResponse,
    CompleteRequest,
    DimensionResponse,
    ReportResponse,
    SeedResponse,
    SessionResponse,
    StartRequest,
    TurnResponse,
)
from job_radar.interviews.domain import (
    AnswerOutcome,
    DimensionScores,
    InterviewReport,
    InterviewSession,
    InterviewTurn,
)
from job_radar.interviews.service import InterviewService

router = APIRouter(prefix="/interviews", tags=["interviews"])

@router.post("/questions/seed", response_model=SeedResponse)
async def seed_questions(
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> SeedResponse:
    created, total = await service.seed_questions()
    return SeedResponse(created=created, total=total)


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def start_interview(
    request: StartRequest,
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> SessionResponse:
    return _session_response(
        await service.start(
            request.user_id,
            job_id=request.job_id,
            target_role=request.target_role,
            mode=request.mode,
            max_questions=request.max_questions,
        )
    )


@router.get("/{session_id}", response_model=SessionResponse)
async def get_interview(
    session_id: Annotated[uuid.UUID, Path()],
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> SessionResponse:
    return _session_response(await service.get(user_id, session_id))


@router.post("/{session_id}/answers", response_model=AnswerResponse)
async def answer_interview(
    session_id: Annotated[uuid.UUID, Path()],
    request: AnswerRequest,
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> AnswerResponse:
    return _answer_response(await service.answer(request.user_id, session_id, request.answer, request.request_id))


@router.post("/{session_id}/complete", response_model=ReportResponse)
async def complete_interview(
    session_id: Annotated[uuid.UUID, Path()],
    request: CompleteRequest,
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> ReportResponse:
    return _report_response(await service.complete(request.user_id, session_id))


@router.get("/{session_id}/report", response_model=ReportResponse)
async def get_report(
    session_id: Annotated[uuid.UUID, Path()],
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[InterviewService, Depends(get_interview_service)],
) -> ReportResponse:
    report = await service.get_report(user_id, session_id)
    assert report is not None
    return _report_response(report)


def _dimensions(scores: DimensionScores) -> DimensionResponse:
    return DimensionResponse(
        technical=scores.technical,
        communication=scores.communication,
        evidence=scores.evidence,
        job_fit=scores.job_fit,
    )


def _turn_response(turn: InterviewTurn) -> TurnResponse:
    return TurnResponse(
        id=turn.id,
        question_id=turn.question_id,
        position=turn.position,
        depth=turn.depth,
        prompt=turn.prompt,
        answer=turn.answer,
        scores=_dimensions(turn.scores) if turn.scores else None,
        total_score=turn.total_score,
        feedback=turn.feedback,
        strengths=list(turn.strengths),
        gaps=list(turn.gaps),
        evidence_chunk_ids=list(turn.evidence_chunk_ids),
    )


def _session_response(session: InterviewSession) -> SessionResponse:
    current = next((turn for turn in session.turns if turn.id == session.current_turn_id), None)
    return SessionResponse(
        id=session.id,
        user_id=session.user_id,
        job_id=session.job_id,
        target_role=session.target_role,
        mode=session.mode,
        status=session.status,
        max_questions=session.max_questions,
        base_question_count=session.base_question_count,
        current_turn_id=session.current_turn_id,
        current_prompt=current.prompt if current else None,
        turns=[_turn_response(turn) for turn in session.turns],
    )


def _report_response(report: InterviewReport) -> ReportResponse:
    return ReportResponse(
        session_id=report.session_id,
        total_score=report.total_score,
        dimension_scores=_dimensions(report.dimension_scores),
        strengths=list(report.strengths),
        gaps=list(report.gaps),
        weak_categories=list(report.weak_categories),
        summary=report.summary,
        evidence_chunk_ids=list(report.evidence_chunk_ids),
    )


def _answer_response(outcome: AnswerOutcome) -> AnswerResponse:
    return AnswerResponse(
        session=_session_response(outcome.session),
        scored_turn=_turn_response(outcome.scored_turn),
        next_prompt=outcome.next_prompt,
        report=_report_response(outcome.report) if outcome.report else None,
    )
