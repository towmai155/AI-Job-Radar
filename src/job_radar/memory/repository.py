"""SQLAlchemy persistence for knowledge conversations and user memories."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.db.models import (
    KnowledgeConversationRecord,
    KnowledgeMessageRecord,
    UserMemoryRecord,
    UserRecord,
)
from job_radar.memory.domain import Conversation, Memory, Message


def _conversation(record: KnowledgeConversationRecord) -> Conversation:
    return Conversation(
        record.id,
        record.user_id,
        record.title,
        record.summary,
        record.summarized_message_count,
        record.created_at,
        record.updated_at,
    )


def _message(record: KnowledgeMessageRecord) -> Message:
    return Message(
        record.id,
        record.conversation_id,
        record.role,
        record.content,
        tuple(record.citations),
        record.insufficient_evidence,
        record.created_at,
    )


def _memory(record: UserMemoryRecord) -> Memory:
    return Memory(
        record.id,
        record.user_id,
        record.kind,
        record.content,
        record.source_message_id,
        record.created_at,
        record.updated_at,
    )


class MemoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_conversation(self, user_id: uuid.UUID, title: str) -> Conversation:
        await self._ensure_user(user_id)
        record = KnowledgeConversationRecord(user_id=user_id, title=title)
        self._session.add(record)
        await self._session.flush()
        return _conversation(record)

    async def list_conversations(self, user_id: uuid.UUID) -> list[Conversation]:
        result = await self._session.execute(
            select(KnowledgeConversationRecord)
            .where(KnowledgeConversationRecord.user_id == user_id)
            .order_by(KnowledgeConversationRecord.updated_at.desc())
        )
        return [_conversation(record) for record in result.scalars()]

    async def get_conversation(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> Conversation | None:
        result = await self._session.execute(
            select(KnowledgeConversationRecord).where(
                KnowledgeConversationRecord.id == conversation_id,
                KnowledgeConversationRecord.user_id == user_id,
            )
        )
        record = result.scalar_one_or_none()
        return _conversation(record) if record else None

    async def delete_conversation(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> bool:
        result = await self._session.execute(
            delete(KnowledgeConversationRecord).where(
                KnowledgeConversationRecord.id == conversation_id,
                KnowledgeConversationRecord.user_id == user_id,
            )
        )
        return bool(result.rowcount)

    async def update_summary(
        self, conversation_id: uuid.UUID, summary: str, summarized_message_count: int
    ) -> Conversation:
        record = await self._session.get(KnowledgeConversationRecord, conversation_id)
        if record is None:
            raise RuntimeError("CONVERSATION_NOT_FOUND")
        record.summary = summary
        record.summarized_message_count = summarized_message_count
        await self._session.flush()
        await self._session.refresh(record)
        return _conversation(record)

    async def add_message(
        self,
        conversation_id: uuid.UUID,
        role: str,
        content: str,
        *,
        citations: list[dict[str, object]] | None = None,
        insufficient_evidence: bool = False,
    ) -> Message:
        record = KnowledgeMessageRecord(
            conversation_id=conversation_id,
            role=role,
            content=content,
            citations=citations or [],
            insufficient_evidence=insufficient_evidence,
        )
        self._session.add(record)
        conversation = await self._session.get(KnowledgeConversationRecord, conversation_id)
        if conversation is not None:
            conversation.updated_at = func.now()
        await self._session.flush()
        return _message(record)

    async def list_messages(
        self, conversation_id: uuid.UUID, limit: int = 100, offset: int = 0
    ) -> list[Message]:
        result = await self._session.execute(
            select(KnowledgeMessageRecord)
            .where(KnowledgeMessageRecord.conversation_id == conversation_id)
            .order_by(KnowledgeMessageRecord.created_at.asc())
            .offset(offset)
            .limit(limit)
        )
        return [_message(record) for record in result.scalars()]

    async def count_messages(self, conversation_id: uuid.UUID) -> int:
        result = await self._session.execute(
            select(func.count(KnowledgeMessageRecord.id)).where(
                KnowledgeMessageRecord.conversation_id == conversation_id
            )
        )
        return int(result.scalar_one())

    async def list_memories(self, user_id: uuid.UUID) -> list[Memory]:
        result = await self._session.execute(
            select(UserMemoryRecord)
            .where(UserMemoryRecord.user_id == user_id)
            .order_by(UserMemoryRecord.updated_at.desc())
        )
        return [_memory(record) for record in result.scalars()]

    async def add_memory(
        self,
        user_id: uuid.UUID,
        kind: str,
        content: str,
        source_message_id: uuid.UUID | None = None,
    ) -> tuple[Memory, bool]:
        await self._ensure_user(user_id)
        result = await self._session.execute(
            select(UserMemoryRecord).where(
                UserMemoryRecord.user_id == user_id,
                UserMemoryRecord.kind == kind,
                UserMemoryRecord.content == content,
            )
        )
        existing = result.scalar_one_or_none()
        if existing is not None:
            return _memory(existing), False
        record = UserMemoryRecord(
            user_id=user_id,
            kind=kind,
            content=content,
            source_message_id=source_message_id,
        )
        self._session.add(record)
        await self._session.flush()
        return _memory(record), True

    async def delete_memory(self, user_id: uuid.UUID, memory_id: uuid.UUID) -> bool:
        result = await self._session.execute(
            delete(UserMemoryRecord).where(
                UserMemoryRecord.id == memory_id,
                UserMemoryRecord.user_id == user_id,
            )
        )
        return bool(result.rowcount)

    async def _ensure_user(self, user_id: uuid.UUID) -> None:
        if await self._session.get(UserRecord, user_id) is None:
            self._session.add(UserRecord(id=user_id))
            await self._session.flush()
