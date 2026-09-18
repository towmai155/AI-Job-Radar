"""PostgreSQL persistence adapter for mock interviews."""

from __future__ import annotations

import hashlib
import uuid
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.db.models import (
    InterviewQuestionRecord,
    InterviewReportRecord,
    InterviewSessionRecord,
    InterviewTurnRecord,
    UserRecord,
)
from job_radar.interviews.domain import (
    DimensionScores,
    InterviewMode,
    InterviewQuestion,
    InterviewReport,
    InterviewSession,
    InterviewStatus,
    InterviewTurn,
)
from job_radar.interviews.model import EvaluationPayload
from job_radar.interviews.seed import QUESTIONS


def _question(record: InterviewQuestionRecord) -> InterviewQuestion:
    return InterviewQuestion(
        id=record.id,
        category=record.category,
        question=record.question,
        difficulty=record.difficulty,
        skills=tuple(record.skills),
        reference_points=tuple(record.reference_points),
        follow_ups=tuple(record.follow_ups),
    )


def _turn(record: InterviewTurnRecord) -> InterviewTurn:
    raw = record.scores
    scores = DimensionScores(**raw) if raw else None
    return InterviewTurn(
        id=record.id,
        session_id=record.session_id,
        question_id=record.question_id,
        position=record.position,
        depth=record.depth,
        prompt=record.prompt,
        answer=record.answer,
        scores=scores,
        total_score=record.total_score,
        feedback=record.feedback,
        strengths=tuple(record.strengths),
        gaps=tuple(record.gaps),
        evidence_chunk_ids=tuple(uuid.UUID(value) for value in record.evidence_chunk_ids),
    )


class InterviewRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_answer(self, session_id: uuid.UUID, request_id: uuid.UUID) -> None:
        """Serialize request replay and answers until the enclosing UoW exits.

        Transaction advisory locks also work across API workers and release on
        failure/cancellation. Request first, session second is the fixed order.
        """
        for kind, value in (("request", request_id), ("session", session_id)):
            lock_id = uuid.uuid5(uuid.NAMESPACE_URL, f"job-radar-interview:{kind}:{value}")
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": int.from_bytes(lock_id.bytes[:8], "big", signed=True)},
            )

    async def seed_questions(self) -> tuple[int, int]:
        result = await self._session.execute(select(InterviewQuestionRecord.question_hash))
        existing = set(result.scalars().all())
        created = 0
        for item in QUESTIONS:
            digest = hashlib.sha256(item.question.encode("utf-8")).hexdigest()
            if digest in existing:
                continue
            self._session.add(
                InterviewQuestionRecord(
                    question_hash=digest,
                    category=item.category,
                    question=item.question,
                    difficulty=item.difficulty,
                    skills=list(item.skills),
                    reference_points=list(item.reference_points),
                    follow_ups=list(item.follow_ups),
                )
            )
            created += 1
        await self._session.flush()
        return created, len(QUESTIONS)

    async def ensure_question(self, item: InterviewQuestion) -> InterviewQuestion:
        """Persist a generated question once so interview turns keep an FK."""
        digest = hashlib.sha256(item.question.strip().encode("utf-8")).hexdigest()
        result = await self._session.execute(
            select(InterviewQuestionRecord).where(InterviewQuestionRecord.question_hash == digest)
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = InterviewQuestionRecord(
                question_hash=digest,
                category=item.category,
                question=item.question.strip(),
                difficulty=item.difficulty,
                skills=list(item.skills),
                reference_points=list(item.reference_points),
                follow_ups=list(item.follow_ups),
            )
            self._session.add(record)
            await self._session.flush()
        elif len(item.follow_ups) > len(record.follow_ups):
            record.follow_ups = list(dict.fromkeys([*record.follow_ups, *item.follow_ups]))[:3]
            await self._session.flush()
        return _question(record)

    async def list_questions(self) -> list[InterviewQuestion]:
        result = await self._session.execute(
            select(InterviewQuestionRecord).order_by(
                InterviewQuestionRecord.category, InterviewQuestionRecord.question_hash
            )
        )
        return [_question(record) for record in result.scalars().all()]

    async def get_question(self, question_id: uuid.UUID) -> InterviewQuestion | None:
        record = await self._session.get(InterviewQuestionRecord, question_id)
        return _question(record) if record else None

    async def create_session(
        self,
        user_id: uuid.UUID,
        *,
        job_id: uuid.UUID | None,
        target_role: str,
        mode: InterviewMode,
        max_questions: int,
    ) -> InterviewSessionRecord:
        await self._ensure_user(user_id)
        record = InterviewSessionRecord(
            user_id=user_id,
            job_id=job_id,
            target_role=target_role,
            mode=mode.value,
            status=InterviewStatus.ACTIVE,
            max_questions=max_questions,
            base_question_count=0,
            asked_question_ids=[],
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def add_turn(
        self,
        session: InterviewSessionRecord,
        question: InterviewQuestion,
        *,
        prompt: str,
        depth: int,
        evidence_chunk_ids: tuple[uuid.UUID, ...],
        new_base_question: bool,
    ) -> InterviewTurnRecord:
        turns = await self._turn_records(session.id)
        record = InterviewTurnRecord(
            session_id=session.id,
            question_id=question.id,
            position=len(turns) + 1,
            depth=depth,
            prompt=prompt,
            strengths=[],
            gaps=[],
            evidence_chunk_ids=[str(item) for item in evidence_chunk_ids],
        )
        self._session.add(record)
        await self._session.flush()
        session.current_turn_id = record.id
        if new_base_question:
            session.base_question_count += 1
            session.asked_question_ids = [*session.asked_question_ids, str(question.id)]
        await self._session.flush()
        return record

    async def set_turn_answer(
        self,
        turn_id: uuid.UUID,
        *,
        answer: str,
        request_id: uuid.UUID,
        evaluation: EvaluationPayload,
        total_score: int,
        evidence_chunk_ids: tuple[uuid.UUID, ...],
    ) -> InterviewTurn:
        record = await self._session.get(InterviewTurnRecord, turn_id)
        if record is None:
            raise LookupError("interview turn not found")
        record.answer = answer
        record.answer_request_id = request_id
        record.scores = {
            "technical": evaluation.technical,
            "communication": evaluation.communication,
            "evidence": evaluation.evidence,
            "job_fit": evaluation.job_fit,
        }
        record.total_score = total_score
        record.feedback = evaluation.feedback
        record.strengths = evaluation.strengths
        record.gaps = evaluation.gaps
        record.evidence_chunk_ids = [str(item) for item in evidence_chunk_ids]
        record.answered_at = datetime.now(UTC)
        await self._session.flush()
        return _turn(record)

    async def get_turn_by_request(self, user_id: uuid.UUID, request_id: uuid.UUID) -> InterviewTurn | None:
        result = await self._session.execute(select(InterviewTurnRecord).join(InterviewSessionRecord).where(
            InterviewTurnRecord.answer_request_id == request_id, InterviewSessionRecord.user_id == user_id))
        record = result.scalar_one_or_none()
        return _turn(record) if record else None

    async def get_session_record(
        self, user_id: uuid.UUID, session_id: uuid.UUID
    ) -> InterviewSessionRecord | None:
        result = await self._session.execute(
            select(InterviewSessionRecord).where(
                InterviewSessionRecord.id == session_id,
                InterviewSessionRecord.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_session(
        self, user_id: uuid.UUID, session_id: uuid.UUID
    ) -> InterviewSession | None:
        record = await self.get_session_record(user_id, session_id)
        if record is None:
            return None
        turns = [_turn(item) for item in await self._turn_records(record.id)]
        return InterviewSession(
            id=record.id,
            user_id=record.user_id,
            job_id=record.job_id,
            target_role=record.target_role,
            mode=InterviewMode(record.mode or InterviewMode.HYBRID.value),
            status=InterviewStatus(record.status),
            max_questions=record.max_questions,
            base_question_count=record.base_question_count,
            current_turn_id=record.current_turn_id,
            asked_question_ids=tuple(uuid.UUID(value) for value in record.asked_question_ids),
            turns=tuple(turns),
            created_at=record.created_at,
        )

    async def weak_categories(self, user_id: uuid.UUID) -> tuple[str, ...]:
        sessions = await self._session.execute(
            select(InterviewSessionRecord.id)
            .where(
                InterviewSessionRecord.user_id == user_id,
                InterviewSessionRecord.status == InterviewStatus.COMPLETED,
            )
            .order_by(InterviewSessionRecord.completed_at.desc())
            .limit(3)
        )
        session_ids = list(sessions.scalars().all())
        if not session_ids:
            return ()
        result = await self._session.execute(
            select(InterviewQuestionRecord.category)
            .join(
                InterviewTurnRecord, InterviewTurnRecord.question_id == InterviewQuestionRecord.id
            )
            .where(
                InterviewTurnRecord.session_id.in_(session_ids),
                InterviewTurnRecord.total_score < 60,
            )
        )
        counts = Counter(result.scalars().all())
        return tuple(item for item, _ in counts.most_common(3))

    async def complete_session(self, record: InterviewSessionRecord) -> None:
        record.status = InterviewStatus.COMPLETED
        record.current_turn_id = None
        record.completed_at = datetime.now(UTC)
        await self._session.flush()

    async def save_report(self, report: InterviewReport) -> InterviewReport:
        record = InterviewReportRecord(
            session_id=report.session_id,
            total_score=report.total_score,
            dimension_scores={
                "technical": report.dimension_scores.technical,
                "communication": report.dimension_scores.communication,
                "evidence": report.dimension_scores.evidence,
                "job_fit": report.dimension_scores.job_fit,
            },
            strengths=list(report.strengths),
            gaps=list(report.gaps),
            weak_categories=list(report.weak_categories),
            summary=report.summary,
            evidence_chunk_ids=[str(item) for item in report.evidence_chunk_ids],
        )
        self._session.add(record)
        await self._session.flush()
        return report

    async def get_report(self, session_id: uuid.UUID) -> InterviewReport | None:
        result = await self._session.execute(
            select(InterviewReportRecord).where(InterviewReportRecord.session_id == session_id)
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None
        return InterviewReport(
            session_id=record.session_id,
            total_score=record.total_score,
            dimension_scores=DimensionScores(**record.dimension_scores),
            strengths=tuple(record.strengths),
            gaps=tuple(record.gaps),
            weak_categories=tuple(record.weak_categories),
            summary=record.summary,
            evidence_chunk_ids=tuple(uuid.UUID(value) for value in record.evidence_chunk_ids),
        )

    async def _turn_records(self, session_id: uuid.UUID) -> list[InterviewTurnRecord]:
        result = await self._session.execute(
            select(InterviewTurnRecord)
            .where(InterviewTurnRecord.session_id == session_id)
            .order_by(InterviewTurnRecord.position)
        )
        return list(result.scalars().all())

    async def _ensure_user(self, user_id: uuid.UUID) -> None:
        if await self._session.get(UserRecord, user_id) is None:
            self._session.add(UserRecord(id=user_id))
            await self._session.flush()
