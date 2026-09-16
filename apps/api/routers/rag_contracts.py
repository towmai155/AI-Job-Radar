"""Pydantic contracts shared by the RAG HTTP routers."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DocumentType = Literal[
    "job",
    "resume",
    "project",
    "interview_question",
    "interview_review",
    "technical_knowledge",
    "career_guide",
    "company_research",
    "general",
]


class DocumentIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    document_type: DocumentType
    title: str = Field(min_length=1, max_length=240)
    content: str = Field(min_length=10, max_length=200_000)
    source: str | None = Field(default=None, max_length=2048)
    metadata: dict[str, object] = Field(default_factory=dict)


class DocumentResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    document_type: str
    title: str
    source: str | None
    chunk_count: int
    deduplicated: bool


class DocumentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=240)
    document_type: DocumentType | None = None
    tags: list[str] | None = Field(default=None, max_length=20)


class KnowledgeRebuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID


class KnowledgeRebuildResponse(BaseModel):
    rebuilt_documents: int
    rebuilt_chunks: int
    skipped_documents: int
    failed_documents: list[str] = Field(default_factory=list)


class DocumentUploadResponse(DocumentResponse):
    file_name: str
    media_type: str
    page_count: int
    ocr_pages: list[int]
    ocr_image_count: int
    extraction_method: str
    stored_path: str


class KnowledgeDocumentListItem(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    document_type: str
    title: str
    source: str | None
    chunk_count: int
    created_at: str | None
    has_original_file: bool
    file_name: str | None
    media_type: str | None
    file_size: int | None
    stored_path: str | None
    tags: list[str] = Field(default_factory=list)


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    query: str = Field(min_length=2, max_length=1000)
    document_types: list[DocumentType] = Field(default_factory=list, max_length=9)
    top_k: int = Field(default=5, ge=1, le=20)


class SearchHitResponse(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_type: str
    content: str
    score: float
    dense_similarity: float | None
    bm25_score: float | None
    metadata: dict[str, object]


class SearchResponse(BaseModel):
    query: str
    rewritten_queries: list[str]
    retried: bool
    evidence_chunk_ids: list[uuid.UUID]
    hits: list[SearchHitResponse]


class ConversationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8_000)


class KnowledgeAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    question: str = Field(min_length=2, max_length=2_000)
    document_types: list[DocumentType] = Field(default_factory=list, max_length=9)
    top_k: int = Field(default=8, ge=1, le=12)
    history: list[ConversationMessage] = Field(default_factory=list, max_length=10)
    conversation_id: uuid.UUID | None = None


class CitationResponse(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_type: str
    title: str
    content: str
    score: float
    metadata: dict[str, object]


class KnowledgeAnswerResponse(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    question: str
    answer: str
    insufficient_evidence: bool
    rewritten_queries: list[str]
    citations: list[CitationResponse]
    follow_up_questions: list[str]
    memory_ids: list[uuid.UUID]
    tools_used: list[str] = Field(default_factory=list)
    created_memories: list[MemoryResponse]
    context: ContextUsageResponse


class InterviewPrepStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    goal: str = Field(min_length=2, max_length=2_000)
    conversation_id: uuid.UUID | None = None


class InterviewPrepResumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: uuid.UUID
    answer: str = Field(min_length=1, max_length=2_000)
    reply_token: uuid.UUID


class InterviewPrepResponse(BaseModel):
    agent_run_id: uuid.UUID
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    status: str
    answer: str
    pending_question: str | None
    citations: tuple[dict[str, object], ...]
    tools_used: tuple[str, ...]
    tool_call_count: int
    issues: tuple[str, ...]


class ContextUsageResponse(BaseModel):
    total_messages: int
    included_messages: int
    summarized_messages: int
    context_chars: int
    compressed: bool


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    user_id: uuid.UUID
    title: str = Field(default="新对话", min_length=1, max_length=120)


class ConversationResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    summary: str
    summarized_message_count: int
    created_at: str
    updated_at: str


class MessageResponse(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    citations: list[dict[str, object]]
    insufficient_evidence: bool
    created_at: str


class MemoryCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    user_id: uuid.UUID
    kind: Literal["profile", "preference", "goal", "skill", "constraint", "other"]
    content: str = Field(min_length=2, max_length=500)


class MemoryResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    kind: str
    content: str
    source_message_id: uuid.UUID | None
    created_at: str
    updated_at: str


class ExternalSeedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID


class ExternalSeedResponse(BaseModel):
    created: int
    total: int
