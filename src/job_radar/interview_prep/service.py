"""Application service for a small, bounded, resumable interview-preparation Agent."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from fastapi import HTTPException, status

from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.interview_prep.domain import InterviewPrepRun
from job_radar.interview_prep.graph import AgentState, InterviewPrepGraph, initial_state
from job_radar.interview_prep.repository import InterviewPrepRepository
from job_radar.memory.domain import Message
from job_radar.memory.service import MemoryService

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]


@dataclass(frozen=True)
class InterviewPrepResult:
    run_id: uuid.UUID
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    status: str
    answer: str
    pending_question: str | None
    citations: tuple[dict[str, object], ...]
    tools_used: tuple[str, ...]
    tool_call_count: int
    issues: tuple[str, ...]


class InterviewPrepService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        memory: MemoryService,
        graph: InterviewPrepGraph,
        database_url: str | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._memory = memory
        self._graph = graph
        self._database_url = database_url

    async def start(
        self, user_id: uuid.UUID, goal: str, conversation_id: uuid.UUID | None
    ) -> InterviewPrepResult:
        conversation, _ = await self._memory.begin_agent_turn(user_id, conversation_id, goal)
        state = initial_state(goal)
        async with self._uow_factory() as uow:
            run = await InterviewPrepRepository(uow.session).create(
                user_id, conversation.id, "running", dict(state))
        state = await self._run(state, user_id, run.id)
        message = await self._record_reply(user_id, conversation.id, state)
        state["assistant_message_id"] = str(message.id)
        async with self._uow_factory() as uow:
            assert uow.session is not None
            run = await InterviewPrepRepository(uow.session).update(run.id, state["status"], dict(state))
        return self._result(run, state, message.id)

    async def resume(
        self,
        user_id: uuid.UUID,
        run_id: uuid.UUID,
        answer: str,
        reply_token: uuid.UUID,
    ) -> InterviewPrepResult:
        run = await self._get_run(user_id, run_id)
        state = _state(run.state)
        if state["last_reply_token"] == str(reply_token):
            return self._result(run, state, _message_id(state))
        if run.status != "waiting_user":
            raise HTTPException(status.HTTP_409_CONFLICT, "该面试准备任务当前不在等待回复。")
        await self._memory.begin_agent_turn(user_id, run.conversation_id, answer)
        state["messages"] = [*state["messages"], {"role": "user", "content": answer}]
        state["pending_question"] = None
        state["decision"] = {}
        state["status"] = "running"
        state["last_reply_token"] = str(reply_token)
        state = await self._run(state, user_id, run.id, answer)
        state["last_reply_token"] = str(reply_token)
        message = await self._record_reply(user_id, run.conversation_id, state)
        state["assistant_message_id"] = str(message.id)
        async with self._uow_factory() as uow:
            assert uow.session is not None
            saved = await InterviewPrepRepository(uow.session).update(
                run.id, state["status"], dict(state)
            )
        return self._result(saved, state, message.id)

    async def _run(self, state, user_id, run_id, answer=None):
        if self._database_url:
            return await self._graph.run_persisted(state, user_id, run_id, self._database_url, answer)
        return await self._graph.run(state, user_id)

    async def waiting_for_conversation(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> InterviewPrepResult | None:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            run = await InterviewPrepRepository(uow.session).get_waiting_for_conversation(
                user_id, conversation_id
            )
        if run is None:
            return None
        state = _state(run.state)
        return self._result(run, state, _message_id(state))

    async def _get_run(self, user_id: uuid.UUID, run_id: uuid.UUID) -> InterviewPrepRun:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            run = await InterviewPrepRepository(uow.session).get_for_user(user_id, run_id)
        if run is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "面试准备任务不存在。")
        return run

    async def _record_reply(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID, state: AgentState
    ) -> Message:
        waiting = state["status"] == "waiting_user"
        content = state["pending_question"] if waiting else state["answer"]
        if not content:
            content = "当前无法继续面试准备，请补充目标岗位或相关经历。"
        return await self._memory.record_agent_reply(
            user_id,
            conversation_id,
            content,
            state["citations"] if not waiting else [],
            insufficient_evidence=bool(state["issues"]) if not waiting else False,
        )

    @staticmethod
    def _result(
        run: InterviewPrepRun, state: AgentState, message_id: uuid.UUID
    ) -> InterviewPrepResult:
        tools = tuple(
            dict.fromkeys(
                item["tool"] for item in state["tool_results"] if isinstance(item.get("tool"), str)
            )
        )
        return InterviewPrepResult(
            run.id,
            run.conversation_id,
            message_id,
            state["status"],
            state["answer"],
            state["pending_question"],
            tuple(state["citations"]),
            tools,
            state["tool_call_count"],
            tuple(state["issues"]),
        )


def _state(value: dict[str, object]) -> AgentState:
    """Loaded JSON is untrusted; reject corrupted state rather than silently executing it."""
    required = set(AgentState.__annotations__)
    if not required.issubset(value):
        raise HTTPException(status.HTTP_409_CONFLICT, "面试准备任务状态不完整，无法恢复。")
    return cast(AgentState, value)


def _message_id(state: AgentState) -> uuid.UUID:
    try:
        return uuid.UUID(str(state["assistant_message_id"]))
    except (TypeError, ValueError):
        raise HTTPException(status.HTTP_409_CONFLICT, "面试准备任务缺少回复记录。") from None
