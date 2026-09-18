"""FastAPI dependency injection for application services."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Request

from job_radar.agent_tasks.artifacts import ProfessionalArtifactStore
from job_radar.agent_tasks.registry import ToolExecutor
from job_radar.agent_tasks.service import AgentTaskService
from job_radar.applications.service import ApplicationService
from job_radar.db.session import SessionFactory
from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.interview_prep.graph import InterviewPrepGraph, InterviewPrepTools
from job_radar.interview_prep.service import InterviewPrepService
from job_radar.interviews.service import InterviewService
from job_radar.job_analyses.service import JobAnalysisService
from job_radar.job_captures.ocr import JobFieldOcr
from job_radar.job_captures.service import JobCaptureService
from job_radar.jobs.service import JobService
from job_radar.llm.runtime import RuntimeModelGateway
from job_radar.llm.settings import ModelSettingsStore
from job_radar.memory.service import MemoryService
from job_radar.profiles.service import CandidateProfileService
from job_radar.rag.answering import KnowledgeAnswerService
from job_radar.rag.files import KnowledgeFileStore
from job_radar.rag.parsing import DocumentParser
from job_radar.rag.service import RagService
from job_radar.rag.tools import ReadOnlyQaTools
from job_radar.resume_optimization.service import ResumeOptimizationService
from job_radar.resume_optimization.tool import ResumeOptimizationTool


def _uow_factory(request: Request) -> Callable[[], SqlAlchemyUnitOfWork]:
    session_factory: SessionFactory = request.app.state.session_factory
    return lambda: SqlAlchemyUnitOfWork(session_factory)


def get_profile_service(request: Request) -> CandidateProfileService:
    return CandidateProfileService(_uow_factory(request))


def get_job_service(request: Request) -> JobService:
    return JobService(_uow_factory(request), request.app.state.model_gateway)


def get_job_capture_service(request: Request) -> JobCaptureService:
    return JobCaptureService(_uow_factory(request))


def get_job_field_ocr(request: Request) -> JobFieldOcr:
    return request.app.state.job_field_ocr


def get_application_service(request: Request) -> ApplicationService:
    return ApplicationService(_uow_factory(request))


def get_job_analysis_service(request: Request) -> JobAnalysisService:
    return JobAnalysisService(_uow_factory(request), request.app.state.model_gateway)


def get_resume_optimization_service(request: Request) -> ResumeOptimizationService:
    return ResumeOptimizationService(_uow_factory(request), request.app.state.model_gateway)


def get_model_settings_store(request: Request) -> ModelSettingsStore:
    return request.app.state.model_settings_store


def get_model_gateway(request: Request) -> RuntimeModelGateway:
    return request.app.state.model_gateway


def get_rag_service(request: Request) -> RagService:
    return RagService(
        _uow_factory(request),
        request.app.state.embedding,
        request.app.state.query_rewriter,
        request.app.state.settings,
    )


def get_knowledge_answer_service(request: Request) -> KnowledgeAnswerService:
    uow_factory = _uow_factory(request)
    resume_service = ResumeOptimizationService(uow_factory, request.app.state.model_gateway)
    return KnowledgeAnswerService(
        get_rag_service(request),
        request.app.state.model_gateway,
        ReadOnlyQaTools(
            uow_factory,
            ResumeOptimizationTool(uow_factory, resume_service),
        ),
    )


def get_memory_service(request: Request) -> MemoryService:
    return MemoryService(
        _uow_factory(request),
        request.app.state.model_gateway,
        request.app.state.settings,
    )


def get_interview_prep_service(request: Request) -> InterviewPrepService:
    uow_factory = _uow_factory(request)
    memory = get_memory_service(request)
    tools = InterviewPrepTools(uow_factory, get_rag_service(request))
    return InterviewPrepService(
        uow_factory,
        memory,
        InterviewPrepGraph(request.app.state.model_gateway, tools),
        request.app.state.settings.database_url,
    )


def get_agent_task_service(request: Request) -> AgentTaskService:
    uow = _uow_factory(request)
    memory = get_memory_service(request)
    interview_service = InterviewService(
        uow,
        get_rag_service(request),
        request.app.state.interview_llm,
    )
    executor = ToolExecutor(
        InterviewPrepTools(uow, get_rag_service(request)), ApplicationService(uow), ReadOnlyQaTools(uow),
        job_analyses=JobAnalysisService(uow, request.app.state.model_gateway),
        resume_optimizations=ResumeOptimizationService(uow, request.app.state.model_gateway),
        artifacts=ProfessionalArtifactStore(uow),
        interview_service=interview_service,
        job_captures=JobCaptureService(uow),
    )
    return AgentTaskService(
        uow,
        request.app.state.model_gateway,
        executor,
        request.app.state.settings.database_url,
        memory_recall=memory,
    )


def get_document_parser(request: Request) -> DocumentParser:
    return request.app.state.document_parser


def get_knowledge_file_store(request: Request) -> KnowledgeFileStore:
    return request.app.state.knowledge_file_store


def get_interview_service(request: Request) -> InterviewService:
    return InterviewService(
        _uow_factory(request),
        get_rag_service(request),
        request.app.state.interview_llm,
    )
