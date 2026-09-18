"""HTTP entry point for AI Job Radar."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from apps.api.routers import (
    agent_tasks,
    applications,
    interviews,
    job_analyses,
    job_captures,
    jobs,
    model_settings,
    profiles,
    rag,
    resume_optimization,
)
from job_radar.core.config import Settings, get_settings
from job_radar.core.logging import configure_logging
from job_radar.db.health import check_dependencies
from job_radar.db.session import create_session_factory
from job_radar.job_captures.ocr import JobFieldOcr
from job_radar.llm.runtime import ModelProviderError, RuntimeModelGateway
from job_radar.llm.settings import ModelSettingsStore
from job_radar.rag.files import KnowledgeFileStore
from job_radar.rag.parsing import DocumentParser
from job_radar.rag.rewriting import SimpleQueryRewriter


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the API without opening network connections at import time."""
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.session_factory = create_session_factory(app_settings.database_url)
        app.state.settings = app_settings
        app.state.model_settings_store = ModelSettingsStore(app_settings.model_settings_path)
        app.state.model_gateway = RuntimeModelGateway(
            app.state.model_settings_store,
            timeout_seconds=app_settings.model_request_timeout_seconds,
        )
        app.state.embedding = app.state.model_gateway
        app.state.query_rewriter = SimpleQueryRewriter()
        app.state.document_parser = DocumentParser(
            max_pdf_pages=app_settings.knowledge_pdf_max_pages
        )
        app.state.job_field_ocr = JobFieldOcr()
        app.state.knowledge_file_store = KnowledgeFileStore(app_settings.knowledge_upload_directory)
        app.state.interview_llm = app.state.model_gateway
        try:
            yield
        finally:
            await app.state.model_gateway.close()
            await app.state.session_factory.dispose()

    app = FastAPI(
        title="AI Job Radar API",
        version="0.1.0",
        description="Controlled and auditable job-search assistance API.",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Any) -> Any:
        request.state.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(ModelProviderError)
    async def model_provider_error(request: Request, exc: ModelProviderError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": str(exc), "request_id": request.state.request_id},
        )

    @app.get("/health/live", tags=["health"])
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"], response_model=None)
    async def ready() -> dict[str, str | dict[str, str]] | JSONResponse:
        health = await check_dependencies(app_settings)
        if health.ready:
            return health.as_response()
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=health.as_response()
        )

    app.include_router(profiles.router, prefix=app_settings.api_prefix)
    app.include_router(agent_tasks.router, prefix=app_settings.api_prefix)
    app.include_router(jobs.router, prefix=app_settings.api_prefix)
    app.include_router(job_captures.router, prefix=app_settings.api_prefix)
    app.include_router(applications.router, prefix=app_settings.api_prefix)
    app.include_router(rag.router, prefix=app_settings.api_prefix)
    app.include_router(interviews.router, prefix=app_settings.api_prefix)
    app.include_router(job_analyses.router, prefix=app_settings.api_prefix)
    app.include_router(resume_optimization.router, prefix=app_settings.api_prefix)
    app.include_router(model_settings.router, prefix=app_settings.api_prefix)
    return app


app = create_app()
