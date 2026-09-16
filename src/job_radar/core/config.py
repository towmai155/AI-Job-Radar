"""Typed application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the API and its infrastructure adapters."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="JOB_RADAR_", extra="ignore")

    environment: str = "development"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    database_url: str = "postgresql+asyncpg://job_radar:change-me@localhost:5432/job_radar"
    model_settings_path: str = "storage/model_settings.json"
    model_request_timeout_seconds: int = 60
    embedding_dimensions: int = 512
    rag_chunk_size: int = 800
    rag_chunk_overlap: int = 100
    rag_rrf_k: int = 60
    rag_candidate_limit: int = 20
    rag_low_confidence_similarity: float = 0.35
    knowledge_upload_max_bytes: int = 20 * 1024 * 1024
    knowledge_pdf_max_pages: int = 100
    knowledge_upload_directory: str = "storage/knowledge_uploads"
    context_recent_messages: int = 10
    context_compression_trigger: int = 16
    context_max_chars: int = 8_000
    context_summary_max_chars: int = 3_000


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings; tests can instantiate Settings directly."""
    return Settings()
