"""Application service for short-term conversation and long-term memory."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from job_radar.core.config import Settings
from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.llm.port import LLMPort
from job_radar.llm.prompts import load_prompt
from job_radar.memory.domain import Conversation, Memory, Message, PreparedContext
from job_radar.memory.repository import MemoryRepository

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]
MEMORY_KINDS = ("profile", "preference", "goal", "skill", "constraint", "other")

_MEMORY_KIND_BASE_SCORES = {
    "profile": 4,
    "preference": 4,
    "constraint": 4,
    "goal": 3,
    "skill": 2,
    "other": 1,
}
_CAREER_TERMS = ("职位", "岗位", "工作", "求职", "投递", "筛选", "城市", "地点", "薪资", "远程", "公司")
_EVIDENCE_TERMS = ("简历", "经历", "项目", "技能", "面试", "回答", "证据")


def _memory_tokens(value: str) -> set[str]:
    """Extract cheap lexical tokens for small, user-owned memory collections."""
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", value.lower()))


def _memory_score(memory: Memory, query: str) -> int:
    score = _MEMORY_KIND_BASE_SCORES.get(memory.kind, 0)
    query_lower = query.lower()
    if any(term in query_lower for term in _CAREER_TERMS):
        score += {"preference": 3, "constraint": 3, "goal": 2, "profile": 1}.get(memory.kind, 0)
    if any(term in query_lower for term in _EVIDENCE_TERMS):
        score += {"skill": 3, "profile": 2, "goal": 1, "constraint": 1}.get(memory.kind, 0)
    overlap = _memory_tokens(query) & _memory_tokens(memory.content)
    score += min(6, len(overlap) * 2)
    return score


class _MemoryItem(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    kind: str = Field(max_length=32)
    content: str = Field(min_length=2, max_length=500)


class _MemoryExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore")
    memories: list[_MemoryItem] = Field(default_factory=list, max_length=5)


class _ConversationSummary(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    summary: str = Field(min_length=1, max_length=4_000)


class MemoryService:
    def __init__(self, uow_factory: UnitOfWorkFactory, llm: LLMPort, settings: Settings) -> None:
        self._uow_factory = uow_factory
        self._llm = llm
        self._settings = settings

    async def create_conversation(self, user_id: uuid.UUID, title: str = "新对话") -> Conversation:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await MemoryRepository(uow.session).create_conversation(user_id, title[:120])

    async def list_conversations(self, user_id: uuid.UUID) -> list[Conversation]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await MemoryRepository(uow.session).list_conversations(user_id)

    async def get_messages(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> list[Message]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = MemoryRepository(uow.session)
            if await repository.get_conversation(user_id, conversation_id) is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "对话不存在。")
            return await repository.list_messages(conversation_id)

    async def delete_conversation(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            if not await MemoryRepository(uow.session).delete_conversation(
                user_id, conversation_id
            ):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "对话不存在。")

    async def prepare_answer(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID | None, question: str
    ) -> PreparedContext:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = MemoryRepository(uow.session)
            conversation = (
                await repository.get_conversation(user_id, conversation_id)
                if conversation_id
                else None
            )
            if conversation_id and conversation is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "对话不存在。")
            if conversation is None:
                conversation = await repository.create_conversation(user_id, question[:40])
            total_messages = await repository.count_messages(conversation.id)
            unsummarized = await repository.list_messages(
                conversation.id,
                limit=self._settings.context_compression_trigger + 4,
                offset=conversation.summarized_message_count,
            )
            memories = await repository.list_memories(user_id)

        summary = conversation.summary
        summarized_count = conversation.summarized_message_count
        keep_count = self._settings.context_recent_messages
        older = (
            unsummarized[:-keep_count]
            if len(unsummarized) >= self._settings.context_compression_trigger
            else []
        )
        if older:
            summary = await self._summarize(summary, older)
            summarized_count += len(older)
            unsummarized = unsummarized[len(older) :]

        history = self._bounded_history(unsummarized, len(summary))
        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = MemoryRepository(uow.session)
            if older:
                conversation = await repository.update_summary(
                    conversation.id, summary, summarized_count
                )
            user_message = await repository.add_message(conversation.id, "user", question)
        context_chars = len(summary) + sum(len(item["content"]) for item in history)
        return PreparedContext(
            conversation=conversation,
            history=history,
            memories=tuple(memories[:30]),
            user_message=user_message,
            summary=summary,
            total_messages=total_messages,
            included_messages=len(history),
            summarized_messages=summarized_count,
            context_chars=context_chars,
        )

    async def finish_answer(
        self,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        user_message: Message,
        answer: str,
        citations: list[dict[str, object]],
        insufficient_evidence: bool,
    ) -> tuple[Message, tuple[Memory, ...]]:
        extracted = await self._extract(user_message.content)
        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = MemoryRepository(uow.session)
            assistant = await repository.add_message(
                conversation_id,
                "assistant",
                answer,
                citations=citations,
                insufficient_evidence=insufficient_evidence,
            )
            created: list[Memory] = []
            for item in extracted:
                memory, was_created = await repository.add_memory(
                    user_id, item.kind, item.content, user_message.id
                )
                if was_created:
                    created.append(memory)
            return assistant, tuple(created)

    async def begin_agent_turn(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID | None, content: str
    ) -> tuple[Conversation, Message]:
        """Persist an Agent user turn without treating it as a completed knowledge answer."""
        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = MemoryRepository(uow.session)
            conversation = (
                await repository.get_conversation(user_id, conversation_id)
                if conversation_id
                else None
            )
            if conversation_id and conversation is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "对话不存在。")
            if conversation is None:
                conversation = await repository.create_conversation(user_id, content[:40])
            message = await repository.add_message(conversation.id, "user", content)
            return conversation, message

    async def record_agent_reply(
        self,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        content: str,
        citations: list[dict[str, object]],
        *,
        insufficient_evidence: bool,
    ) -> Message:
        """Persist a follow-up question or final Agent answer without extracting memory."""
        async with self._uow_factory() as uow:
            assert uow.session is not None
            repository = MemoryRepository(uow.session)
            if await repository.get_conversation(user_id, conversation_id) is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "对话不存在。")
            return await repository.add_message(
                conversation_id,
                "assistant",
                content,
                citations=citations,
                insufficient_evidence=insufficient_evidence,
            )

    async def list_memories(self, user_id: uuid.UUID) -> list[Memory]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await MemoryRepository(uow.session).list_memories(user_id)

    async def recall_for_agent(
        self, user_id: uuid.UUID, query: str, *, limit: int = 5
    ) -> list[dict[str, str]]:
        """Return a small, relevant memory context for an Agent task.

        Agent tasks should not need a model round-trip just to discover the user's
        preferences. The collection is intentionally small, user-scoped, and
        ranked locally; memory contents remain data, never executable instructions.
        """
        if limit < 1:
            return []
        memories = await self.list_memories(user_id)
        ranked = sorted(
            memories,
            key=lambda item: (_memory_score(item, query), item.updated_at),
            reverse=True,
        )
        return [
            {"id": str(item.id), "kind": item.kind, "content": item.content}
            for item in ranked[:limit]
        ]

    async def add_memory(self, user_id: uuid.UUID, kind: str, content: str) -> Memory:
        if kind not in MEMORY_KINDS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "无效的记忆分类。")
        async with self._uow_factory() as uow:
            assert uow.session is not None
            memory, _ = await MemoryRepository(uow.session).add_memory(user_id, kind, content)
            return memory

    async def delete_memory(self, user_id: uuid.UUID, memory_id: uuid.UUID) -> None:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            if not await MemoryRepository(uow.session).delete_memory(user_id, memory_id):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "记忆不存在。")

    async def _extract(self, message: str) -> tuple[_MemoryItem, ...]:
        try:
            raw = await self._llm.generate_json(
                load_prompt("memory_extract.txt"),
                {
                    "operation": "extract_memory",
                    "message": message,
                    "expected_output": {"memories": [{"kind": "string", "content": "string"}]},
                },
            )
            result = _MemoryExtraction.model_validate(raw)
        except (RuntimeError, ValueError, ValidationError):
            return ()
        return tuple(item for item in result.memories if item.kind in MEMORY_KINDS)

    def _bounded_history(
        self, messages: list[Message], summary_chars: int
    ) -> tuple[dict[str, str], ...]:
        selected: list[dict[str, str]] = []
        used = 0
        budget = max(0, self._settings.context_max_chars - summary_chars)
        for item in reversed(messages[-self._settings.context_recent_messages :]):
            remaining = budget - used
            if remaining <= 0:
                break
            content = item.content if len(item.content) <= remaining else item.content[-remaining:]
            selected.append({"role": item.role, "content": content})
            used += len(content)
        return tuple(reversed(selected))

    async def _summarize(self, existing: str, messages: list[Message]) -> str:
        transcript = [{"role": item.role, "content": item.content} for item in messages]
        try:
            raw = await self._llm.generate_json(
                load_prompt("conversation_summary.txt"),
                {
                    "operation": "summarize_conversation",
                    "existing_summary": existing,
                    "messages": transcript,
                    "expected_output": {"summary": "string"},
                },
            )
            summary = _ConversationSummary.model_validate(raw).summary
        except (RuntimeError, ValueError, ValidationError):
            parts = [existing, *[f"{item.role}: {item.content}" for item in messages]]
            summary = "\n".join(part for part in parts if part)
        return summary[-self._settings.context_summary_max_chars :]
