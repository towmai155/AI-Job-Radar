"""Knowledge retrieval and grounded-answer HTTP endpoints."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from apps.api.dependencies import get_knowledge_answer_service, get_memory_service, get_rag_service
from apps.api.routers.rag_contracts import (
    CitationResponse,
    ContextUsageResponse,
    KnowledgeAnswerRequest,
    KnowledgeAnswerResponse,
    SearchHitResponse,
    SearchRequest,
    SearchResponse,
)
from apps.api.routers.rag_memory import memory_response
from job_radar.memory.domain import Memory, PreparedContext
from job_radar.memory.service import MemoryService
from job_radar.rag.answering import KnowledgeAnswer, KnowledgeAnswerService
from job_radar.rag.domain import RetrievalResult
from job_radar.rag.service import RagService

router = APIRouter()

@router.post("/search", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> SearchResponse:
    result = await service.search(
        request.user_id,
        request.query,
        document_types=tuple(request.document_types),
        top_k=request.top_k,
    )
    return _search_response(result)


@router.post("/answer", response_model=KnowledgeAnswerResponse)
async def answer(
    request: KnowledgeAnswerRequest,
    service: Annotated[KnowledgeAnswerService, Depends(get_knowledge_answer_service)],
    memory_service: Annotated[MemoryService, Depends(get_memory_service)],
) -> KnowledgeAnswerResponse:
    prepared = await memory_service.prepare_answer(
        request.user_id, request.conversation_id, request.question
    )
    history = prepared.history or tuple(item.model_dump() for item in request.history)
    result = await service.answer(
        request.user_id,
        request.question,
        document_types=tuple(request.document_types),
        top_k=request.top_k,
        history=history,
        memories=tuple(
            {"id": str(item.id), "kind": item.kind, "content": item.content}
            for item in prepared.memories
        ),
        conversation_summary=prepared.summary,
    )
    citation_payload = [
        {
            "chunk_id": str(item.chunk_id),
            "document_id": str(item.document_id),
            "document_type": item.document_type,
            "title": item.title,
            "content": item.content,
            "score": item.score,
            "metadata": item.metadata,
        }
        for item in result.citations
    ]
    assistant, created = await memory_service.finish_answer(
        request.user_id,
        prepared.conversation.id,
        prepared.user_message,
        result.answer,
        citation_payload,
        result.insufficient_evidence,
    )
    return _answer_response(result, prepared, assistant.id, created)


@router.post("/answer/stream")
async def stream_answer(
    request: KnowledgeAnswerRequest,
    service: Annotated[KnowledgeAnswerService, Depends(get_knowledge_answer_service)],
    memory_service: Annotated[MemoryService, Depends(get_memory_service)],
) -> StreamingResponse:
    """Stream an auditable answer lifecycle followed by answer text deltas over SSE."""

    async def events():  # type: ignore[no-untyped-def]
        try:
            yield _sse("status", {"stage": "conversation_prepared"})
            prepared = await memory_service.prepare_answer(
                request.user_id, request.conversation_id, request.question
            )
            history = prepared.history or tuple(item.model_dump() for item in request.history)
            trace_events: asyncio.Queue[tuple[str, dict[str, object]]] = asyncio.Queue()

            async def trace(stage: str, detail: dict[str, object]) -> None:
                await trace_events.put((stage, detail))

            answer_task = asyncio.create_task(
                service.answer(
                    request.user_id,
                    request.question,
                    document_types=tuple(request.document_types),
                    top_k=request.top_k,
                    history=history,
                    memories=tuple(
                        {"id": str(item.id), "kind": item.kind, "content": item.content}
                        for item in prepared.memories
                    ),
                    conversation_summary=prepared.summary,
                    trace=trace,
                )
            )
            while not answer_task.done() or not trace_events.empty():
                try:
                    stage, detail = await asyncio.wait_for(trace_events.get(), timeout=0.1)
                except TimeoutError:
                    continue
                yield _sse("status", {"stage": stage, **detail})
            result = await answer_task
            assistant, created = await memory_service.finish_answer(
                request.user_id,
                prepared.conversation.id,
                prepared.user_message,
                result.answer,
                [
                    {
                        "chunk_id": str(item.chunk_id),
                        "document_id": str(item.document_id),
                        "document_type": item.document_type,
                        "title": item.title,
                        "content": item.content,
                        "score": item.score,
                        "metadata": item.metadata,
                    }
                    for item in result.citations
                ],
                result.insufficient_evidence,
            )
            for offset in range(0, len(result.answer), 32):
                yield _sse("answer_delta", {"text": result.answer[offset : offset + 32]})
            response = _answer_response(result, prepared, assistant.id, created)
            yield _sse("complete", response.model_dump(mode="json"))
        except Exception as exc:
            yield _sse("error", {"detail": str(exc)})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _search_response(result: RetrievalResult) -> SearchResponse:
    hits = [
        SearchHitResponse(
            chunk_id=hit.chunk_id,
            document_id=hit.document_id,
            document_type=hit.document_type,
            content=hit.content,
            score=hit.score,
            dense_similarity=hit.dense_similarity,
            bm25_score=hit.bm25_score,
            metadata=hit.metadata,
        )
        for hit in result.hits
    ]
    return SearchResponse(
        query=result.query,
        rewritten_queries=list(result.rewritten_queries),
        retried=result.retried,
        evidence_chunk_ids=[hit.chunk_id for hit in result.hits],
        hits=hits,
    )


def _answer_response(
    result: KnowledgeAnswer,
    prepared: PreparedContext,
    message_id: uuid.UUID,
    created_memories: tuple[Memory, ...],
) -> KnowledgeAnswerResponse:
    return KnowledgeAnswerResponse(
        conversation_id=prepared.conversation.id,
        message_id=message_id,
        question=result.question,
        answer=result.answer,
        insufficient_evidence=result.insufficient_evidence,
        rewritten_queries=list(result.rewritten_queries),
        citations=[
            CitationResponse(
                chunk_id=item.chunk_id,
                document_id=item.document_id,
                document_type=item.document_type,
                title=item.title,
                content=item.content,
                score=item.score,
                metadata=item.metadata,
            )
            for item in result.citations
        ],
        follow_up_questions=list(result.follow_up_questions),
        memory_ids=list(result.memory_ids),
        tools_used=list(result.tool_names),
        created_memories=[memory_response(item) for item in created_memories],
        context=ContextUsageResponse(
            total_messages=prepared.total_messages,
            included_messages=prepared.included_messages,
            summarized_messages=prepared.summarized_messages,
            context_chars=prepared.context_chars,
            compressed=prepared.summarized_messages > 0,
        ),
    )


def _sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
