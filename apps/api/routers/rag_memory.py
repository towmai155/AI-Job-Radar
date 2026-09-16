"""Conversation history and long-term memory HTTP endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from apps.api.dependencies import get_memory_service
from apps.api.routers.rag_contracts import (
    ConversationCreateRequest,
    ConversationResponse,
    MemoryCreateRequest,
    MemoryResponse,
    MessageResponse,
)
from job_radar.memory.domain import Conversation, Memory, Message
from job_radar.memory.service import MemoryService

router = APIRouter()


def conversation_response(item: Conversation) -> ConversationResponse:
    return ConversationResponse(
        id=item.id,
        user_id=item.user_id,
        title=item.title,
        summary=item.summary,
        summarized_message_count=item.summarized_message_count,
        created_at=item.created_at.isoformat(),
        updated_at=item.updated_at.isoformat(),
    )


def message_response(item: Message) -> MessageResponse:
    return MessageResponse(
        id=item.id,
        conversation_id=item.conversation_id,
        role=item.role,
        content=item.content,
        citations=list(item.citations),
        insufficient_evidence=item.insufficient_evidence,
        created_at=item.created_at.isoformat(),
    )


def memory_response(item: Memory) -> MemoryResponse:
    return MemoryResponse(
        id=item.id,
        user_id=item.user_id,
        kind=item.kind,
        content=item.content,
        source_message_id=item.source_message_id,
        created_at=item.created_at.isoformat(),
        updated_at=item.updated_at.isoformat(),
    )


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    request: ConversationCreateRequest,
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> ConversationResponse:
    return conversation_response(await service.create_conversation(request.user_id, request.title))


@router.get("/conversations", response_model=list[ConversationResponse])
async def list_conversations(
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> list[ConversationResponse]:
    return [conversation_response(item) for item in await service.list_conversations(user_id)]


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageResponse])
async def list_messages(
    conversation_id: uuid.UUID,
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> list[MessageResponse]:
    return [message_response(item) for item in await service.get_messages(user_id, conversation_id)]


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> Response:
    await service.delete_conversation(user_id, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/memories", response_model=list[MemoryResponse])
async def list_memories(
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> list[MemoryResponse]:
    return [memory_response(item) for item in await service.list_memories(user_id)]


@router.post("/memories", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED)
async def add_memory(
    request: MemoryCreateRequest,
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> MemoryResponse:
    return memory_response(await service.add_memory(request.user_id, request.kind, request.content))


@router.delete("/memories/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: uuid.UUID,
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[MemoryService, Depends(get_memory_service)],
) -> Response:
    await service.delete_memory(user_id, memory_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
