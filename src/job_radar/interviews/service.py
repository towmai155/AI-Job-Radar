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
    InterviewMode,
    InterviewQuestion,
    InterviewReport,
    InterviewSession,
    InterviewStatus,
)
from job_radar.interviews.model import EvaluationPayload, GeneratedQuestionPayload, ReportPayload
from job_radar.interviews.repository import InterviewRepository
from job_radar.interviews.scoring import aggregate_score, average_dimensions, rank_questions
from job_radar.jobs.domain import Job
from job_radar.jobs.repository import JobRepository
from job_radar.llm.budget import TaskBudgetContext
from job_radar.llm.port import LLMPort
from job_radar.llm.prompts import load_prompt
from job_radar.profiles.domain import CandidateProfile
from job_radar.profiles.repository import CandidateProfileRepository
from job_radar.rag.domain import KnowledgeDocumentInput
from job_radar.rag.service import RagService

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]
logger = logging.getLogger(__name__)
INTERVIEW_REQUEST_LIMIT = 24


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
        mode: InterviewMode = InterviewMode.HYBRID,
        budget: TaskBudgetContext | None = None,
    ) -> InterviewSession:
        context = await self._load_context(
            user_id, session_id=None, job_id=job_id, target_role=target_role
        )
        mode = InterviewMode(mode)
        budget = budget or TaskBudgetContext(request_limit=INTERVIEW_REQUEST_LIMIT)
        candidates = rank_questions(
            context.questions, context.text, weak_categories=context.weak_categories
        )[:5]
        if not candidates:
            raise HTTPException(status_code=500, detail="面试题库为空，请先初始化题库。")
        if context.job:
            await self._ensure_job_in_rag(user_id, context.job, budget=budget)
        evidence_ids, evidence_text = await self._retrieve_context(
            user_id, self._retrieval_query(context), budget=budget
        )
        first_question, first_prompt = await self._select_question(
            context,
            mode=mode,
            fallback=candidates[0],
            fallback_prompt=None,
            phase="base",
            previous_turns="",
            current_prompt="",
            current_answer="",
            evidence_text=evidence_text,
            excluded_ids=(),
            budget=budget,
        )

        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = InterviewRepository(uow.session)
            record = await repository.create_session(
                user_id,
                job_id=job_id,
                target_role=context.target_role,
                mode=mode,
                max_questions=max_questions,
            )
            first_question = await repository.ensure_question(first_question)
            await repository.add_turn(
                record,
                first_question,
                prompt=first_prompt,
                depth=0,
                evidence_chunk_ids=evidence_ids,
                new_base_question=True,
            )
            session_id = record.id
        return await self.get(user_id, session_id)

    async def answer(
        self,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        answer: str,
        request_id: uuid.UUID,
        *,
        budget: TaskBudgetContext | None = None,
    ) -> AnswerOutcome:
        # Capture the intended turn before waiting. A different concurrent
        # request must not accidentally answer the next question after the lock
        # holder advances the session.
        session = await self.get(user_id, session_id)
        async with self._uow_factory() as lock_uow:
            assert lock_uow.session is not None
            await InterviewRepository(lock_uow.session).lock_answer(session_id, request_id)
            return await self._answer_locked(
                user_id, session_id, answer, request_id,
                expected_turn_id=session.current_turn_id, budget=budget,
            )

    async def _answer_locked(
        self,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        answer: str,
        request_id: uuid.UUID,
        *,
        expected_turn_id: uuid.UUID | None,
        budget: TaskBudgetContext | None = None,
    ) -> AnswerOutcome:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            previous = await InterviewRepository(uow.session).get_turn_by_request(user_id, request_id)
        if previous is not None:
            if previous.session_id != session_id or previous.answer != answer:
                raise HTTPException(status_code=409, detail="答题请求 ID 已用于不同内容。")
            session = await self.get(user_id, session_id)
            return AnswerOutcome(session=session, scored_turn=previous,
                next_prompt=next((turn.prompt for turn in session.turns if turn.id == session.current_turn_id), None),
                report=await self.get_report(user_id, session_id, required=False))
        context = await self._load_context(
            user_id, session_id=session_id, job_id=None, target_role=None
        )
        session = context.session
        assert session is not None
        if session.current_turn_id != expected_turn_id:
            raise HTTPException(status_code=409, detail="面试状态已经变化，请刷新后重试。")
        if session.status is not InterviewStatus.ACTIVE:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该面试已经结束。")
        current = next((turn for turn in session.turns if turn.id == session.current_turn_id), None)
        if current is None:
            raise HTTPException(status_code=409, detail="当前面试没有待回答的问题。")
        if current.answer is not None:
            raise HTTPException(status_code=409, detail="当前问题已经回答。")
        question = next((item for item in context.questions if item.id == current.question_id), None)
        if question is None:
            raise HTTPException(status_code=409, detail="Interview question record is missing")
        budget = budget or TaskBudgetContext(request_limit=INTERVIEW_REQUEST_LIMIT)
        recent = " ".join(
            value for turn in session.turns[-4:] for value in (turn.prompt, turn.answer or "")
        )
        evidence_ids, evidence_text = await self._retrieve_context(
            user_id, f"{recent} {current.prompt} {answer}", budget=budget
        )
        suggested = (
            question.follow_ups[current.depth] if current.depth < len(question.follow_ups) else ""
        )
        if not suggested and current.depth < 2:
            suggested = "请进一步说明你如何验证这个决定的效果。"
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
            budget=budget,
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
        next_question: InterviewQuestion | None = None
        next_depth = 0
        new_base_question = False
        completed = False

        if evaluation.should_follow_up and suggested and current.depth < 2:
            next_depth = current.depth + 1
            next_question, next_prompt = await self._select_question(
                context,
                mode=session.mode,
                fallback=question,
                fallback_prompt=evaluation.follow_up or suggested,
                phase="follow_up",
                previous_turns=recent,
                current_prompt=current.prompt,
                current_answer=answer,
                evidence_text=evidence_text,
                excluded_ids=session.asked_question_ids,
                budget=budget,
            )
        elif session.base_question_count < session.max_questions:
            ranked = rank_questions(
                context.questions,
                f"{context.text} {answer}",
                weak_categories=context.weak_categories,
                excluded_ids=session.asked_question_ids,
            )
            if ranked:
                new_base_question = True
                next_question, next_prompt = await self._select_question(
                    context,
                    mode=session.mode,
                    fallback=ranked[0],
                    fallback_prompt=None,
                    phase="base",
                    previous_turns=recent,
                    current_prompt=current.prompt,
                    current_answer=answer,
                    evidence_text=evidence_text,
                    excluded_ids=session.asked_question_ids,
                    budget=budget,
                )

        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = InterviewRepository(uow.session)
            record = await repository.get_session_record(user_id, session_id)
            if record is None or record.current_turn_id != current.id:
                raise HTTPException(status_code=409, detail="面试状态已经变化，请刷新后重试。")
            scored_turn = await repository.set_turn_answer(
                current.id,
                answer=answer,
                request_id=request_id,
                evaluation=evaluation,
                total_score=total_score,
                evidence_chunk_ids=evidence_ids,
            )
            if next_question is not None and next_prompt is not None:
                next_question = await repository.ensure_question(next_question)
                await repository.add_turn(
                    record,
                    next_question,
                    prompt=next_prompt,
                    depth=next_depth,
                    evidence_chunk_ids=evidence_ids,
                    new_base_question=new_base_question,
                )
            else:
                await repository.complete_session(record)
                completed = True

        report = await self._build_report(user_id, session_id, budget=budget) if completed else None
        refreshed = await self.get(user_id, session_id)
        return AnswerOutcome(
            session=refreshed,
            scored_turn=scored_turn,
            next_prompt=next_prompt,
            report=report,
        )

    async def complete(
        self,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        *,
        budget: TaskBudgetContext | None = None,
    ) -> InterviewReport:
        budget = budget or TaskBudgetContext(request_limit=INTERVIEW_REQUEST_LIMIT)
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
        return await self._build_report(user_id, session_id, budget=budget)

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

    async def _build_report(
        self,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        *,
        budget: TaskBudgetContext | None = None,
    ) -> InterviewReport:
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
            budget=budget,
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
        await self._write_review_to_rag(user_id, report, budget=budget)
        return report

    async def _select_question(
        self,
        context: _Context,
        *,
        mode: InterviewMode,
        fallback: InterviewQuestion,
        fallback_prompt: str | None,
        phase: str,
        previous_turns: str,
        current_prompt: str,
        current_answer: str,
        evidence_text: str,
        excluded_ids: tuple[uuid.UUID, ...],
        budget: TaskBudgetContext,
    ) -> tuple[InterviewQuestion, str]:
        """Generate one adaptive question, with a deterministic bank fallback."""
        fallback_text = fallback_prompt or self._question_prompt(fallback, context.job)
        if mode is not InterviewMode.HYBRID:
            return fallback, fallback_text

        excluded = {
            " ".join(item.question.casefold().split())
            for item in context.questions
            if item.id in excluded_ids
        }
        excluded.add(" ".join(fallback.question.casefold().split()))
        payload = {
            "operation": "generate_interview_question",
            "mode": mode.value,
            "phase": phase,
            "target_role": context.target_role,
            "job_context": context.text[:8000],
            "candidate_profile": self._profile_context(context.profile),
            "retrieved_evidence": evidence_text[:8000],
            "previous_turns": previous_turns[-6000:],
            "current_prompt": current_prompt,
            "current_answer": current_answer[-6000:],
            "excluded_question_texts": list(excluded)[:30],
            "fallback_question": fallback.question,
            "fallback_category": fallback.category,
            "fallback_difficulty": fallback.difficulty,
            "fallback_skills": list(fallback.skills),
            "fallback_reference_points": list(fallback.reference_points),
            "expected_output": {
                "question": "string",
                "category": "string",
                "difficulty": "easy|medium|hard",
                "skills": ["string"],
                "reference_points": ["string"],
                "follow_ups": ["string"],
            },
        }
        try:
            raw = await self._llm.generate_json(
                load_prompt("interview_question_generation.txt"), payload, budget=budget
            )
            generated = GeneratedQuestionPayload.model_validate(raw)
            normalized = " ".join(generated.question.casefold().split())
            if normalized in excluded:
                raise ValueError("generated question duplicated an excluded question")
            follow_ups = list(generated.follow_ups)
            for follow_up in fallback.follow_ups:
                if follow_up not in follow_ups:
                    follow_ups.append(follow_up)
            for follow_up in (
                "请说明你在这个过程中的具体职责和取舍。",
                "如果重新做一次，你会如何改进？",
            ):
                if follow_up not in follow_ups:
                    follow_ups.append(follow_up)
            question = InterviewQuestion(
                id=uuid.uuid4(),
                category=generated.category,
                question=generated.question.strip(),
                difficulty=generated.difficulty,
                skills=tuple(generated.skills),
                reference_points=tuple(generated.reference_points),
                follow_ups=tuple(follow_ups[:3]),
            )
            return question, self._question_prompt(question, context.job)
        except Exception as exc:
            logger.warning(
                "Hybrid question generation failed; falling back to curated bank: %s",
                type(exc).__name__,
            )
            return fallback, fallback_text

    @staticmethod
    def _profile_context(profile: CandidateProfile | None) -> dict[str, object]:
        if profile is None:
            return {}
        return {
            "skills": list(profile.skills),
            "experience_keywords": list(profile.experience_keywords),
            "target_roles": list(profile.target_roles),
        }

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
        self,
        user_id: uuid.UUID,
        query: str,
        *,
        budget: TaskBudgetContext | None = None,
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
            budget=budget,
        )
        return (
            tuple(hit.chunk_id for hit in result.hits),
            "\n".join(hit.content for hit in result.hits),
        )

    async def _ensure_job_in_rag(
        self,
        user_id: uuid.UUID,
        job: Job,
        *,
        budget: TaskBudgetContext | None = None,
    ) -> None:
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
            ),
            budget=budget,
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

    async def _write_review_to_rag(
        self,
        user_id: uuid.UUID,
        report: InterviewReport,
        *,
        budget: TaskBudgetContext | None = None,
    ) -> None:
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
                ),
                budget=budget,
            )
        except Exception as exc:
            logger.warning("Failed to write interview review to RAG: %s", type(exc).__name__)
