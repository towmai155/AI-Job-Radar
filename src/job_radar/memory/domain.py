"""Domain records for conversations, messages, and long-term memories."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Conversation:
    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    summary: str
    summarized_message_count: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class PreparedContext:
    conversation: Conversation
    history: tuple[dict[str, str], ...]
    memories: tuple[Memory, ...]
    user_message: Message
    summary: str
    total_messages: int
    included_messages: int
    summarized_messages: int
    context_chars: int


@dataclass(frozen=True)
class Message:
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    citations: tuple[dict[str, object], ...]
    insufficient_evidence: bool
    created_at: datetime


@dataclass(frozen=True)
class Memory:
    id: uuid.UUID
    user_id: uuid.UUID
    kind: str
    content: str
    source_message_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
