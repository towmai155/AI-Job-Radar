"""Runtime model configuration and RAG embedding maintenance endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from apps.api.dependencies import get_model_gateway, get_model_settings_store, get_rag_service
from job_radar.llm.runtime import RuntimeModelGateway
from job_radar.llm.settings import ModelSettingsStore, RuntimeModelSettings
from job_radar.rag.service import RagService

router = APIRouter(prefix="/model-settings", tags=["model-settings"])
Provider = Literal[
    "fake",
    "deepseek",
    "openai",
    "openrouter",
    "ollama",
    "dashscope",
    "moonshot",
    "zhipu",
    "siliconflow",
    "minimax",
    "custom",
]


class SettingsResponse(BaseModel):
    chat_provider: Provider
    chat_base_url: str
    chat_model: str
    embedding_provider: Provider
    embedding_base_url: str
    embedding_model: str
    embedding_dimensions: int
    has_chat_api_key: bool
    has_embedding_api_key: bool


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    chat_provider: Provider
    chat_api_key: str | None = Field(default=None, max_length=4096)
    clear_chat_api_key: bool = False
    chat_base_url: str = Field(default="", max_length=2048)
    chat_model: str = Field(default="", max_length=240)
    embedding_provider: Provider
    embedding_api_key: str | None = Field(default=None, max_length=4096)
    clear_embedding_api_key: bool = False
    embedding_base_url: str = Field(default="", max_length=2048)
    embedding_model: str = Field(default="", max_length=240)
    embedding_dimensions: int = Field(default=512, ge=512, le=512)


class ReindexRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID


class ReindexResponse(BaseModel):
    reindexed_chunks: int


@router.get("", response_model=SettingsResponse)
async def get_settings(
    store: Annotated[ModelSettingsStore, Depends(get_model_settings_store)],
) -> SettingsResponse:
    return _response(store.load())


@router.put("", response_model=SettingsResponse)
async def update_settings(
    request: SettingsUpdate,
    store: Annotated[ModelSettingsStore, Depends(get_model_settings_store)],
) -> SettingsResponse:
    current = store.load()
    chat_api_key = (
        None
        if request.clear_chat_api_key
        else request.chat_api_key or current.chat_api_key
    )
    embedding_api_key = (
        None
        if request.clear_embedding_api_key
        else request.embedding_api_key or current.embedding_api_key
    )
    saved = store.save(
        RuntimeModelSettings(
            chat_provider=request.chat_provider,
            chat_api_key=chat_api_key,
            chat_base_url=request.chat_base_url,
            chat_model=request.chat_model,
            embedding_provider=request.embedding_provider,
            embedding_api_key=embedding_api_key,
            embedding_base_url=request.embedding_base_url,
            embedding_model=request.embedding_model,
            embedding_dimensions=request.embedding_dimensions,
        )
    )
    return _response(saved)


@router.post("/test")
async def test_settings(
    gateway: Annotated[RuntimeModelGateway, Depends(get_model_gateway)],
) -> dict[str, str]:
    return await gateway.test_connection()


@router.post("/reindex", response_model=ReindexResponse)
async def reindex(
    request: ReindexRequest,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> ReindexResponse:
    return ReindexResponse(reindexed_chunks=await service.reindex(request.user_id))


def _response(settings: RuntimeModelSettings) -> SettingsResponse:
    return SettingsResponse(
        chat_provider=settings.chat_provider,
        chat_base_url=settings.chat_base_url,
        chat_model=settings.chat_model,
        embedding_provider=settings.embedding_provider,
        embedding_base_url=settings.embedding_base_url,
        embedding_model=settings.embedding_model,
        embedding_dimensions=settings.embedding_dimensions,
        has_chat_api_key=bool(settings.chat_api_key),
        has_embedding_api_key=bool(settings.embedding_api_key),
    )
