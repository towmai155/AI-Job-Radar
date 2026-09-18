"""Immutable tool policy: identity and permissions never come from model arguments."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel

from job_radar.agent_tasks.contracts import (
    AnswerMockInterviewArgs,
    DraftArgs,
    EmptyArgs,
    InterviewSessionArgs,
    JobArgs,
    ListJobCapturesArgs,
    ResumeOptimizationArgs,
    SaveJobAnalysisArgs,
    SearchArgs,
    StartMockInterviewArgs,
    ToolOutput,
)
from job_radar.interviews.domain import InterviewReport, InterviewSession, InterviewTurn
from job_radar.llm.budget import TaskBudgetContext


@dataclass(frozen=True)
class ToolSpec:
    name: str
    schema: type[BaseModel]
    allowed_agents: frozenset[str]
    effect: Literal["read", "local_write", "external_effect"] = "read"
    requires_confirmation: bool = False
    idempotency: str = "read"
    timeout_seconds: int = 30
    max_retries: int = 0
    output_schema: type[BaseModel] = ToolOutput
    counts_toward_role_budget: bool = True


ALL_ROLES = frozenset({"interview_prep", "resume_evidence", "application_planner"})
REGISTRY = MappingProxyType({spec.name: spec for spec in (
    ToolSpec("list_jobs", EmptyArgs, ALL_ROLES),
    ToolSpec("list_job_captures", ListJobCapturesArgs, ALL_ROLES),
    ToolSpec("get_job_detail", JobArgs, ALL_ROLES),
    ToolSpec("get_profile", EmptyArgs, ALL_ROLES),
    ToolSpec("search_knowledge", SearchArgs, frozenset({"interview_prep", "resume_evidence"})),
    ToolSpec("list_applications", EmptyArgs, frozenset({"application_planner"})),
    ToolSpec("list_job_analyses", EmptyArgs, ALL_ROLES),
    ToolSpec("list_interview_reports", EmptyArgs, frozenset({"interview_prep", "resume_evidence"})),
    ToolSpec("get_mock_interview", InterviewSessionArgs, frozenset({"interview_prep"})),
    ToolSpec("get_mock_interview_report", InterviewSessionArgs, frozenset({"interview_prep"})),
    ToolSpec(
        "start_mock_interview",
        StartMockInterviewArgs,
        frozenset({"interview_prep"}),
        effect="local_write",
        timeout_seconds=120,
        counts_toward_role_budget=False,
    ),
    ToolSpec(
        "answer_mock_interview",
        AnswerMockInterviewArgs,
        frozenset({"interview_prep"}),
        effect="local_write",
        timeout_seconds=120,
        counts_toward_role_budget=False,
    ),
    ToolSpec(
        "complete_mock_interview",
        InterviewSessionArgs,
        frozenset({"interview_prep"}),
        effect="local_write",
        timeout_seconds=120,
        counts_toward_role_budget=False,
    ),
    ToolSpec("list_memories", EmptyArgs, ALL_ROLES),
    ToolSpec("list_resume_candidates", EmptyArgs, frozenset({"resume_evidence"})),
    ToolSpec("generate_job_analysis", JobArgs, frozenset({"resume_evidence"}), timeout_seconds=120),
    ToolSpec("generate_resume_optimization", ResumeOptimizationArgs,
             frozenset({"resume_evidence"}), timeout_seconds=120),
    ToolSpec("save_job_analysis", SaveJobAnalysisArgs, frozenset({"resume_evidence"}),
             "local_write", True, "preview_id"),
    ToolSpec("prepare_application", DraftArgs, frozenset({"application_planner"}),
             "local_write", True, "preview_id"),
)})


def validate_call(agent: str, name: str, arguments: dict) -> tuple[ToolSpec, dict]:
    spec = REGISTRY.get(name)
    if spec is None or agent not in spec.allowed_agents or spec.effect == "external_effect":
        raise ValueError("工具未授权")
    return spec, spec.schema.model_validate(arguments).model_dump(mode="json")


def tool_schemas(agent: str, *, unbounded_only: bool = False) -> dict:
    return {name: spec.schema.model_json_schema() for name, spec in REGISTRY.items()
            if agent in spec.allowed_agents and spec.effect != "external_effect"
            and (not unbounded_only or not spec.counts_toward_role_budget)}


class ToolExecutor:
    def __init__(self, interview_tools, applications, read_tools=None, *, job_analyses=None,
                 resume_optimizations=None, artifacts=None, interview_service=None,
                 job_captures=None) -> None:
        self._interview = interview_tools
        self._applications = applications
        self._read_tools = read_tools
        self._job_analyses = job_analyses
        self._resume_optimizations = resume_optimizations
        self._artifacts = artifacts
        self._interview_service = interview_service
        self._job_captures = job_captures

    async def read(self, user_id: uuid.UUID, agent: str, name: str, arguments: dict, goal: str,
                   *, task_id: uuid.UUID | None = None, budget: TaskBudgetContext | None = None) -> dict:
        spec, clean = validate_call(agent, name, arguments)
        if spec.effect not in {"read", "local_write"} or spec.requires_confirmation:
            raise ValueError("需要确认的写入必须通过已确认预览执行")
        # No automatic retries in the first release. Every attempt consumes budget.
        async with asyncio.timeout(spec.timeout_seconds):
            if name in {"list_job_analyses", "list_interview_reports", "list_memories"}:
                data = await getattr(self._read_tools, name)(user_id)
            elif name == "list_job_captures":
                data = {"captures": await self._list_job_captures(user_id, clean)}
            elif name == "get_mock_interview":
                service = self._require_interview_service()
                session = await service.get(user_id, uuid.UUID(clean["session_id"]))
                data = {"session": _session_payload(session)}
            elif name == "get_mock_interview_report":
                service = self._require_interview_service()
                report = await service.get_report(
                    user_id, uuid.UUID(clean["session_id"]), required=False
                )
                data = {"report": _report_payload(report) if report else None}
            elif name == "start_mock_interview":
                service = self._require_interview_service()
                session = await service.start(
                    user_id,
                    job_id=uuid.UUID(clean["job_id"]) if clean.get("job_id") else None,
                    target_role=clean.get("target_role"),
                    mode=clean["mode"],
                    max_questions=clean["max_questions"],
                    budget=budget,
                )
                data = {"session_id": str(session.id), "session": _session_payload(session)}
            elif name == "answer_mock_interview":
                service = self._require_interview_service()
                session_id = uuid.UUID(clean["session_id"])
                session = await service.get(user_id, session_id)
                request_id = _agent_request_id(
                    task_id,
                    name,
                    {**clean, "turn_id": str(session.current_turn_id or "")},
                )
                outcome = await service.answer(
                    user_id, session_id, clean["answer"], request_id, budget=budget
                )
                data = {
                    "session": _session_payload(outcome.session),
                    "scored_turn": _turn_payload(outcome.scored_turn),
                    "next_prompt": outcome.next_prompt,
                    "report": _report_payload(outcome.report) if outcome.report else None,
                }
            elif name == "complete_mock_interview":
                service = self._require_interview_service()
                session_id = uuid.UUID(clean["session_id"])
                report = await service.complete(user_id, session_id, budget=budget)
                data = {"session_id": str(session_id), "report": _report_payload(report)}
            elif name == "list_resume_candidates":
                data = {"resumes": await self._resume_optimizations.list_candidates(user_id)}
            elif name == "generate_job_analysis":
                content = await self._job_analyses.generate_content(user_id, uuid.UUID(clean["job_id"]), budget=budget)
                target = await self._job_analyses.target_snapshot(user_id, uuid.UUID(clean["job_id"]))
                data = {"artifact": await self._artifacts.save(user_id, task_id, "job_analysis",
                    target, content.model_dump(mode="json"))}
            elif name == "generate_resume_optimization":
                result = await self._resume_optimizations.generate(user_id,
                    uuid.UUID(clean["resume_document_id"]), uuid.UUID(clean["job_id"]), budget=budget)
                data = {"artifact": await self._artifacts.save(user_id, task_id, "resume_optimization",
                    {"job_id": clean["job_id"], "resume_document_id": clean["resume_document_id"]},
                    result.content.model_dump(mode="json"))}
            elif name == "list_applications":
                records = await self._applications.list_for_user(user_id, limit=20)
                data = {"applications": [{"id": str(r.id), "job_id": str(r.job_id),
                         "status": str(r.status), "draft": r.draft} for r in records]}
            else:
                data = await self._interview.execute(user_id, name, clean, goal, budget=budget)
        error = data.pop("error", None)
        return ToolOutput(tool=name, data=data, error=str(error) if error else None).model_dump()

    def _require_interview_service(self):
        if self._interview_service is None:
            raise RuntimeError("interview service is not configured")
        return self._interview_service

    async def _list_job_captures(self, user_id: uuid.UUID, arguments: dict) -> list[dict]:
        if self._job_captures is None:
            raise RuntimeError("job capture service is not configured")
        captures = await self._job_captures.list_captures(
            user_id,
            limit=arguments["limit"],
            offset=0,
            minimum_score=None,
            status_filter=None,
            query=None,
            sort_by="composite_score",
        )
        if not arguments["include_ignored"]:
            captures = [capture for capture in captures if capture.status != "ignored"]
        return [
            {
                "capture_id": str(capture.id),
                "job_id": str(capture.job_id) if capture.job_id else None,
                "job_title": capture.job_title,
                "company": capture.company,
                "salary": capture.salary,
                "location": capture.location,
                "match_score": capture.match_score,
                "composite_score": capture.composite_score,
                "hr_status": capture.hr_status,
                "status": capture.status,
                "job_tags": list(capture.job_tags[:12]),
                "recommendation": capture.recommendation,
            }
            for capture in captures
        ]


def _agent_request_id(task_id: uuid.UUID | None, name: str, arguments: dict) -> uuid.UUID:
    scope = str(task_id or uuid.NAMESPACE_URL)
    return uuid.uuid5(uuid.NAMESPACE_URL, f"job-radar-agent:{scope}:{name}:{arguments}")


def _scores_payload(scores) -> dict | None:
    if scores is None:
        return None
    return {
        "technical": scores.technical,
        "communication": scores.communication,
        "evidence": scores.evidence,
        "job_fit": scores.job_fit,
    }


def _turn_payload(turn: InterviewTurn) -> dict:
    return {
        "id": str(turn.id),
        "session_id": str(turn.session_id),
        "question_id": str(turn.question_id),
        "position": turn.position,
        "depth": turn.depth,
        "prompt": turn.prompt,
        "answer": turn.answer,
        "scores": _scores_payload(turn.scores),
        "total_score": turn.total_score,
        "feedback": turn.feedback,
        "strengths": list(turn.strengths),
        "gaps": list(turn.gaps),
        "evidence_chunk_ids": [str(item) for item in turn.evidence_chunk_ids],
    }


def _session_payload(session: InterviewSession) -> dict:
    current = next((turn for turn in session.turns if turn.id == session.current_turn_id), None)
    return {
        "id": str(session.id),
        "user_id": str(session.user_id),
        "job_id": str(session.job_id) if session.job_id else None,
        "target_role": session.target_role,
        "mode": session.mode.value,
        "status": session.status.value,
        "max_questions": session.max_questions,
        "base_question_count": session.base_question_count,
        "current_turn_id": str(session.current_turn_id) if session.current_turn_id else None,
        "current_prompt": current.prompt if current else None,
        "turns": [_turn_payload(turn) for turn in session.turns],
    }


def _report_payload(report: InterviewReport | None) -> dict | None:
    if report is None:
        return None
    return {
        "session_id": str(report.session_id),
        "total_score": report.total_score,
        "dimension_scores": _scores_payload(report.dimension_scores),
        "strengths": list(report.strengths),
        "gaps": list(report.gaps),
        "weak_categories": list(report.weak_categories),
        "summary": report.summary,
        "evidence_chunk_ids": [str(item) for item in report.evidence_chunk_ids],
    }
