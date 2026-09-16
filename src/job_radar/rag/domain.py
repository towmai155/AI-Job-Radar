"""Database-independent RAG DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

DOCUMENT_TYPES = frozenset(
    {
        "job",
        "resume",
        "project",
        "interview_question",
        "interview_review",
        "technical_knowledge",
        "career_guide",
        "company_research",
        "general",
    }
)


@dataclass(frozen=True)
class KnowledgeDocumentInput:
    user_id: uuid.UUID
    document_type: str
    title: str
    content: str
    source: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class KnowledgeDocument:
    id: uuid.UUID
    user_id: uuid.UUID
    document_type: str
    title: str
    source: str | None
    chunk_count: int
    metadata: dict[str, object] = field(default_factory=dict)
    created_at: str | None = None


@dataclass(frozen=True)
class StoredChunk:
    id: uuid.UUID
    document_id: uuid.UUID
    user_id: uuid.UUID
    document_type: str
    position: int
    content: str
    metadata: dict[str, object]


@dataclass(frozen=True)
class DenseHit:
    chunk: StoredChunk
    similarity: float


@dataclass(frozen=True)
class RetrievalHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_type: str
    content: str
    score: float
    dense_similarity: float | None
    bm25_score: float | None
    metadata: dict[str, object]


@dataclass(frozen=True)
class RetrievalResult:
    query: str
    rewritten_queries: tuple[str, ...]
    retried: bool
    hits: tuple[RetrievalHit, ...]
