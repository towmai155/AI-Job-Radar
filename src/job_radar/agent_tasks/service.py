"""Ownership checks, per-task database execution lock and idempotent resumes."""

from __future__ import annotations

import hashlib
import json
import uuid

from fastapi import HTTPException
from langgraph.types import Command
from sqlalchemy import text

from job_radar.agent_tasks.checkpoints import postgres_checkpointer
from job_radar.agent_tasks.graph import (
    GLOBAL_CALLS,
    MODEL_CALLS,
    ROLE_CALLS,
    TaskGraph,
    initial_task,
)
from job_radar.agent_tasks.repository import TaskRepository


def _observability_payload(state: dict) -> dict:
    traces = [item for item in state.get("traces", []) if isinstance(item, dict)]
    model_traces = [item for item in traces if item.get("kind") == "model"]
    tool_traces = [item for item in traces if item.get("kind") == "tool"]
    known_tokens = [item["tokens"] for item in traces if isinstance(item.get("tokens"), int)]
    known_input_tokens = [
        item["input_tokens"] for item in traces if isinstance(item.get("input_tokens"), int)
    ]
    known_output_tokens = [
        item["output_tokens"] for item in traces if isinstance(item.get("output_tokens"), int)
    ]
    if not traces:
        usage_state = "none"
    elif len(known_tokens) == len(traces):
        usage_state = "known"
    elif known_tokens:
        usage_state = "partial"
    else:
        usage_state = "unknown"
    return {
        "traces": traces[:100],
        "model_attempts": len(model_traces),
        "tool_attempts": len(tool_traces),
        "failures": sum(item.get("status") == "failed" for item in traces),
        "cached_steps": sum(item.get("status") == "cached" for item in traces),
        "active_seconds": round(float(state.get("active_seconds", 0.0)), 3),
        "model_active_seconds": round(sum(float(item.get("active_seconds", 0.0)) for item in model_traces), 3),
        "tool_active_seconds": round(sum(float(item.get("active_seconds", 0.0)) for item in tool_traces), 3),
        "tokens": sum(known_tokens) if known_tokens else None,
        "input_tokens": sum(known_input_tokens) if known_input_tokens else None,
        "output_tokens": sum(known_output_tokens) if known_output_tokens else None,
        "usage_state": usage_state,
        "memory_count": len(state.get("memory_context", [])),
    }


class AgentTaskService:
    def __init__(self, uow_factory, llm, executor, database_url, memory_recall=None):
        self.repo = TaskRepository(uow_factory)
        self.llm, self.executor, self.database_url = llm, executor, database_url
        self.memory_recall = memory_recall

    async def start(self, request):
        task = await self.repo.create(request.user_id, request.request_id, request.goal, request.conversation_id)
        return await self.execute(request.user_id, uuid.UUID(task["id"]))

    async def resume(self, task_id, request):
        return await self.execute(request.user_id, task_id, request)

    async def delete(self, user_id, task_id) -> None:
        async def delete_checkpoint():
            async with postgres_checkpointer(self.database_url) as saver:
                await saver.adelete_thread(str(task_id))

        # Ownership, terminal-state validation and checkpoint cleanup all occur
        # under the repository's execution lock, also held by resume().
        await self.repo.delete_terminal(user_id, task_id, delete_checkpoint=delete_checkpoint)

    async def execute(self, user_id, task_id, request=None):
        task = await self.repo.get(user_id, task_id, detail=False)
        # Transaction-scoped advisory lock cannot leak into the connection pool.
        # Business writes use separate short transactions; no DB row is held across LLM calls.
        async with postgres_checkpointer(self.database_url) as saver:
            async with self.repo.uow() as lock_uow:
                lock_key = int.from_bytes(task_id.bytes[:8], "big", signed=True)
                acquired = await lock_uow.session.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": lock_key})
                if not acquired:
                    raise HTTPException(409, "任务正在执行，请稍后刷新")
                task = await self.repo.get(user_id, task_id, detail=False)
                graph = TaskGraph(
                    self.llm, self.executor, self.repo, saver,
                    memory_recall=self.memory_recall,
                ).graph
                config = {"configurable": {"thread_id": str(task_id), "user_id": str(user_id)},
                          "recursion_limit": 100}
                snapshot = await graph.aget_state(config)
                command = initial_task(task["goal"]) if not snapshot.values else None
                event_key = None
                if request is not None:
                    event_key = f"resume:{request.request_id}"
                    payload = request.model_dump(mode="json", exclude={"user_id", "request_id"})
                    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
                    previous = await self.repo.get_event(task_id, event_key)
                    if previous and previous["digest"] != digest:
                        raise HTTPException(409, "恢复请求 ID 已用于不同内容")
                    if await self.repo.get_event(task_id, f"done:{request.request_id}"):
                        return await self.repo.get(user_id, task_id)
                    interruptions = snapshot.interrupts
                    if interruptions:
                        current = interruptions[0]
                        if request.interrupt_id is None and request.approved is None and not request.answer:
                            # Crash may have happened after checkpointing a question but
                            # before projecting it into the task table. Surface it first.
                            return await self.project(graph, config, user_id, task_id)
                        if request.interrupt_id != current.id:
                            if not previous:
                                raise HTTPException(409, "该确认已失效，请刷新任务")
                            # Earlier resume succeeded; checkpoint is now at a later question.
                            return await self.project(graph, config, user_id, task_id)
                        if current.value["kind"] == "confirmation":
                            if str(request.preview_id) != current.value["preview"]["id"] or request.approved is None:
                                raise HTTPException(409, "确认必须绑定当前预览")
                        elif not request.answer or request.approved is not None or request.preview_id is not None:
                            raise HTTPException(422, "请填写追问回复")
                        command = Command(resume={current.id: payload})
                    elif request.interrupt_id and not previous:
                        raise HTTPException(409, "任务当前未等待该回复")
                    await self.repo.event(task_id, event_key, "resume", {"digest": digest})
                elif snapshot.interrupts or (snapshot.values and not snapshot.next):
                    return await self.project(graph, config, user_id, task_id)
                try:
                    if command is not None or snapshot.next:
                        await graph.ainvoke(command, config, durability="sync")
                    result = await self.project(graph, config, user_id, task_id)
                    if event_key:
                        await self.repo.event(task_id, f"done:{request.request_id}", "resumed", {})
                    return result
                except Exception:
                    await self.repo.save(task_id, "failed", {"error": "执行中断，可从已保存步骤恢复。"})
                    await self.repo.event(task_id, f"error:{uuid.uuid4()}", "error", {"reason": "执行失败，未保存原始异常或模型响应。"})
                    raise HTTPException(503, "任务执行中断，已保存任务，可刷新后恢复。") from None

    async def project(self, graph, config, user_id, task_id):
        snapshot = await graph.aget_state(config)
        state = snapshot.values
        pending = [{"id": i.id, **i.value} for i in snapshot.interrupts]
        status = "waiting_user" if pending else state.get("status", "running")
        result = {"summary": state.get("summary", ""), "artifacts": state.get("artifacts", []),
                  "issues": state.get("issues", []), "pending": pending,
                  "memories": state.get("memory_context", []),
                  "observability": _observability_payload(state),
                  "budget": {"tool_calls": state.get("calls", 0), "tool_limit": GLOBAL_CALLS,
                             "role_calls": state.get("role_calls", 0), "role_limit": ROLE_CALLS,
                             "model_calls": state.get("model_calls", 0), "model_limit": MODEL_CALLS,
                             "failures": state.get("failures", 0), "active_seconds": state.get("active_seconds", 0)}}
        await self.repo.save(task_id, status, result)
        key = f"pause:{pending[0]['id']}" if pending else f"state:{status}"
        await self.repo.event(task_id, key, "pause" if pending else status, {"budget": result["budget"]})
        return await self.repo.get(user_id, task_id)
