"""JD-aware mock interview application service."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import HTTPException, status

from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.interviews.domain import (
    AnswerOutcome,
    DimensionScores,
    InterviewQuestion,
    InterviewReport,
    InterviewSession,
    InterviewStatus,
)
from job_radar.interviews.model import EvaluationPayload, ReportPayload
from job_radar.interviews.repository import InterviewRepository
from job_radar.interviews.scoring import aggregate_score, average_dimensions, rank_questions
from job_radar.jobs.domain import Job
from job_radar.jobs.repository import JobRepository
from job_radar.llm.port import LLMPort
from job_radar.llm.prompts import load_prompt
from job_radar.profiles.domain import CandidateProfile
from job_radar.profiles.repository import CandidateProfileRepository
from job_radar.rag.domain import KnowledgeDocumentInput
from job_radar.rag.service import RagService

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Context:
    session: InterviewSession | None
    profile: CandidateProfile | None
    job: Job | None
    questions: list[InterviewQuestion]
    weak_categories: tuple[str, ...]
    target_role: str
    text: str


class InterviewService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        rag_service: RagService,
        llm: LLMPort,
    ) -> None:
        self._uow_factory = uow_factory
        self._rag = rag_service
        self._llm = llm

    async def seed_questions(self) -> tuple[int, int]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await InterviewRepository(uow.session).seed_questions()

    async def start(
        self,
        user_id: uuid.UUID,
        *,
        job_id: uuid.UUID | None,
        target_role: str | None,
        max_questions: int,
    ) -> InterviewSession:
        context = await self._load_context(
            user_id, session_id=None, job_id=job_id, target_role=target_role
        )
        candidates = rank_questions(
            context.questions, context.text, weak_categories=context.weak_categories
        )[:5]
        if not candidates:
            raise HTTPException(status_code=500, detail="面试题库为空，请先初始化题库。")
        if context.job:
            await self._ensure_job_in_rag(user_id, context.job)
        evidence_ids, _ = await self._retrieve_context(
            user_id, self._retrieval_query(context)
        )
        first_prompt = self._question_prompt(candidates[0], context.job)

        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = InterviewRepository(uow.session)
            record = await repository.create_session(
                user_id,
                job_id=job_id,
                target_role=context.target_role,
                max_questions=max_questions,
            )
            await repository.add_turn(
                record,
                candidates[0],
                prompt=first_prompt,
                depth=0,
                evidence_chunk_ids=evidence_ids,
                new_base_question=True,
            )
            session_id = record.id
        return await self.get(user_id, session_id)

    async def answer(self, user_id: uuid.UUID, session_id: uuid.UUID, answer: str) -> AnswerOutcome:
        context = await self._load_context(
            user_id, session_id=session_id, job_id=None, target_role=None
        )
        session = context.session
        assert session is not None
        if session.status is not InterviewStatus.ACTIVE:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该面试已经结束。")
        current = next((turn for turn in session.turns if turn.id == session.current_turn_id), None)
        if current is None:
            raise HTTPException(status_code=409, detail="当前面试没有待回答的问题。")
        if current.answer is not None:
            raise HTTPException(status_code=409, detail="当前问题已经回答。")
        question = next(item for item in context.questions if item.id == current.question_id)
        recent = " ".join(
            value for turn in session.turns[-4:] for value in (turn.prompt, turn.answer or "")
        )
        evidence_ids, evidence_text = await self._retrieve_context(
            user_id, f"{recent} {current.prompt} {answer}"
        )
        suggested = (
            question.follow_ups[current.depth] if current.depth < len(question.follow_ups) else ""
        )
        raw = await self._llm.generate_json(
            load_prompt("interview_evaluation.txt"),
            {
                "operation": "evaluate_answer",
                "prompt": current.prompt,
                "answer": answer,
                "depth": current.depth,
                "reference_points": list(question.reference_points),
                "job_context": context.text,
                "retrieved_evidence": evidence_text,
                "suggested_follow_up": suggested,
                "expected_output": {
                    "relevance": "0-10",
                    "is_off_topic": "boolean",
                    "technical": "0-10",
                    "communication": "0-10",
                    "evidence": "0-10",
                    "job_fit": "0-10",
                    "feedback": "string",
                    "strengths": ["string"],
                    "gaps": ["string"],
                    "should_follow_up": "boolean",
                    "follow_up": "string or null",
                },
            },
        )
        evaluation = EvaluationPayload.model_validate(raw)
        if evaluation.is_off_topic or evaluation.relevance < 2:
            scores = DimensionScores(
                technical=0,
                communication=min(evaluation.communication, 3),
                evidence=0,
                job_fit=0,
            )
        else:
            scores = DimensionScores(
                technical=evaluation.technical,
                communication=evaluation.communication,
                evidence=evaluation.evidence,
                job_fit=evaluation.job_fit,
            )
        total_score = aggregate_score(scores)

        next_prompt: str | None = None
        completed = False
        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = InterviewRepository(uow.session)
            record = await repository.get_session_record(user_id, session_id)
            if record is None or record.current_turn_id != current.id:
                raise HTTPException(status_code=409, detail="面试状态已经变化，请刷新后重试。")
            scored_turn = await repository.set_turn_answer(
                current.id,
                answer=answer,
                evaluation=evaluation,
                total_score=total_score,
                evidence_chunk_ids=evidence_ids,
            )
            if evaluation.should_follow_up and suggested and current.depth < 2:
                next_prompt = evaluation.follow_up or suggested
                await repository.add_turn(
                    record,
                    question,
                    prompt=next_prompt,
                    depth=current.depth + 1,
                    evidence_chunk_ids=evidence_ids,
                    new_base_question=False,
                )
            elif record.base_question_count < record.max_questions:
                ranked = rank_questions(
                    context.questions,
                    f"{context.text} {answer}",
                    weak_categories=context.weak_categories,
                    excluded_ids=tuple(uuid.UUID(value) for value in record.asked_question_ids),
                )
                if ranked:
                    next_prompt = self._question_prompt(ranked[0], context.job)
                    await repository.add_turn(
                        record,
                        ranked[0],
                        prompt=next_prompt,
                        depth=0,
                        evidence_chunk_ids=evidence_ids,
                        new_base_question=True,
                    )
                else:
                    await repository.complete_session(record)
                    completed = True
            else:
                await repository.complete_session(record)
                completed = True

        report = await self._build_report(user_id, session_id) if completed else None
        refreshed = await self.get(user_id, session_id)
        return AnswerOutcome(
            session=refreshed,
            scored_turn=scored_turn,
            next_prompt=next_prompt,
            report=report,
        )

    async def complete(self, user_id: uuid.UUID, session_id: uuid.UUID) -> InterviewReport:
        session = await self.get(user_id, session_id)
        existing = await self.get_report(user_id, session_id, required=False)
        if existing:
            return existing
        if not any(turn.answer for turn in session.turns):
            raise HTTPException(status_code=409, detail="至少回答一道题后才能生成报告。")
        if session.status is InterviewStatus.ACTIVE:
            async with self._uow_factory() as uow:
                assert uow.session is not None
                repository = InterviewRepository(uow.session)
                record = await repository.get_session_record(user_id, session_id)
                assert record is not None
                await repository.complete_session(record)
        return await self._build_report(user_id, session_id)

    async def get(self, user_id: uuid.UUID, session_id: uuid.UUID) -> InterviewSession:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            result = await InterviewRepository(uow.session).get_session(user_id, session_id)
        if result is None:
            raise HTTPException(status_code=404, detail="未找到该模拟面试。")
        return result

    async def get_report(
        self, user_id: uuid.UUID, session_id: uuid.UUID, *, required: bool = True
    ) -> InterviewReport | None:
        await self.get(user_id, session_id)
        async with self._uow_factory() as uow:
            assert uow.session is not None
            report = await InterviewRepository(uow.session).get_report(session_id)
        if report is None and required:
            raise HTTPException(status_code=404, detail="该面试尚未生成报告。")
        return report

    async def _build_report(self, user_id: uuid.UUID, session_id: uuid.UUID) -> InterviewReport:
        session = await self.get(user_id, session_id)
        answered = [turn for turn in session.turns if turn.scores is not None]
        dimensions = average_dimensions([turn.scores for turn in answered if turn.scores])
        total = aggregate_score(dimensions)
        strengths = tuple(dict.fromkeys(item for turn in answered for item in turn.strengths))[:5]
        gaps = tuple(dict.fromkeys(item for turn in answered for item in turn.gaps))[:5]

        async with self._uow_factory() as uow:
            assert uow.session is not None
            questions = await InterviewRepository(uow.session).list_questions()
        categories = {item.id: item.category for item in questions}
        weak_categories = tuple(
            dict.fromkeys(
                categories[turn.question_id]
                for turn in answered
                if turn.total_score is not None and turn.total_score < 60
            )
        )[:5]
        evidence_ids = tuple(
            dict.fromkeys(item for turn in answered for item in turn.evidence_chunk_ids)
        )
        raw = await self._llm.generate_json(
            load_prompt("interview_report.txt"),
            {
                "operation": "build_report",
                "total_score": total,
                "dimension_scores": dimensions.__dict__,
                "strengths": strengths,
                "gaps": gaps,
                "weak_categories": weak_categories,
                "expected_output": {"summary": "string"},
            },
        )
        summary = ReportPayload.model_validate(raw).summary
        report = InterviewReport(
            session_id=session_id,
            total_score=total,
            dimension_scores=dimensions,
            strengths=strengths,
            gaps=gaps,
            weak_categories=weak_categories,
            summary=summary,
            evidence_chunk_ids=evidence_ids,
        )
        async with self._uow_factory() as uow:
            assert uow.session is not None
            await InterviewRepository(uow.session).save_report(report)
        await self._write_review_to_rag(user_id, report)
        return report

    async def _load_context(
        self,
        user_id: uuid.UUID,
        *,
        session_id: uuid.UUID | None,
        job_id: uuid.UUID | None,
        target_role: str | None,
    ) -> _Context:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            interviews = InterviewRepository(uow.session)
            await interviews.seed_questions()
            session = await interviews.get_session(user_id, session_id) if session_id else None
            effective_job_id = session.job_id if session else job_id
            job = (
                await JobRepository(uow.session).get_for_user(user_id, effective_job_id)
                if effective_job_id
                else None
            )
            if effective_job_id and job is None:
                raise HTTPException(status_code=404, detail="未找到用于模拟面试的职位。")
            profile = await CandidateProfileRepository(uow.session).get_for_user(user_id)
            questions = await interviews.list_questions()
            weak_categories = await interviews.weak_categories(user_id)
        effective_role = (
            session.target_role
            if session
            else (
                target_role
                or (job.title if job else "")
                or (profile.target_roles[0] if profile and profile.target_roles else "通用技术")
            )
        )
        parts = [effective_role]
        if job:
            parts.extend([job.title, job.raw_text, *job.requirements, *job.responsibilities])
        if profile:
            parts.extend([*profile.skills, *profile.experience_keywords, *profile.target_roles])
        parts.extend(weak_categories)
        return _Context(
            session=session,
            profile=profile,
            job=job,
            questions=questions,
            weak_categories=weak_categories,
            target_role=effective_role,
            text=" ".join(item for item in parts if item),
        )

    async def _retrieve_context(
        self, user_id: uuid.UUID, query: str
    ) -> tuple[tuple[uuid.UUID, ...], str]:
        result = await self._rag.search(
            user_id,
            query,
            document_types=(
                "job",
                "resume",
                "project",
                "interview_question",
                "interview_review",
                "technical_knowledge",
            ),
            top_k=5,
        )
        return (
            tuple(hit.chunk_id for hit in result.hits),
            "\n".join(hit.content for hit in result.hits),
        )

    async def _ensure_job_in_rag(self, user_id: uuid.UUID, job: Job) -> None:
        structured = "\n".join(
            (
                f"公司：{job.company}",
                f"职位：{job.title}",
                f"城市：{job.city or '未填写'}",
                f"任职要求：{'、'.join(job.requirements) or '见 JD 原文'}",
                f"岗位职责：{'、'.join(job.responsibilities) or '见 JD 原文'}",
                f"JD 原文：\n{job.raw_text}",
            )
        )
        await self._rag.ingest(
            KnowledgeDocumentInput(
                user_id=user_id,
                document_type="job",
                title=f"{job.company}｜{job.title}",
                content=structured,
                source=f"job:{job.id}",
                metadata={"job_id": str(job.id), "company": job.company, "title": job.title},
            )
        )

    @staticmethod
    def _retrieval_query(context: _Context) -> str:
        if not context.job:
            return context.text
        job = context.job
        return " ".join(
            (
                job.title,
                *job.requirements,
                *job.responsibilities,
                *(context.profile.skills if context.profile else ()),
                *(context.profile.experience_keywords if context.profile else ()),
                *context.weak_categories,
            )
        )

    @staticmethod
    def _question_prompt(question: InterviewQuestion, job: Job | None) -> str:
        if job is None:
            return question.question
        requirements = "、".join(job.requirements[:5]) or "JD 中的核心能力"
        responsibility = job.responsibilities[0] if job.responsibilities else "岗位主要职责"
        return (
            f"岗位背景：你正在面试 {job.company} 的「{job.title}」，"
            f"核心要求包括 {requirements}，职责包括“{responsibility}”。\n"
            f"问题：{question.question}"
        )

    async def _write_review_to_rag(self, user_id: uuid.UUID, report: InterviewReport) -> None:
        content = (
            f"模拟面试总分：{report.total_score}\n"
            f"薄弱类别：{'、'.join(report.weak_categories) or '无'}\n"
            f"改进项：{'、'.join(report.gaps) or '无'}\n"
            f"总结：{report.summary}"
        )
        try:
            await self._rag.ingest(
                KnowledgeDocumentInput(
                    user_id=user_id,
                    document_type="interview_review",
                    title=f"模拟面试复盘 {report.session_id}",
                    content=content,
                    source=f"interview:{report.session_id}",
                    metadata={
                        "session_id": str(report.session_id),
                        "total_score": report.total_score,
                    },
                )
            )
        except Exception as exc:
            logger.warning("Failed to write interview review to RAG: %s", type(exc).__name__)
