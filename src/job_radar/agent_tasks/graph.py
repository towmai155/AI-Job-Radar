"""Serial, bounded specialist graph with durable human interrupts."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from job_radar.agent_tasks.contracts import Artifact, Decision, Plan
from job_radar.agent_tasks.registry import tool_schemas, validate_call
from job_radar.llm.prompts import load_prompt

GLOBAL_CALLS = 12
ROLE_CALLS = 4
MODEL_CALLS = 24
FAILURES = 3
ACTIVE_SECONDS = 300
CONTEXT_CHARS = 24000


class TaskState(TypedDict):
    goal: str
    plan: list[str]
    role_index: int
    decision: dict
    artifacts: list[dict]
    observations: list[dict]
    seen: list[str]
    calls: int
    role_calls: int
    model_calls: int
    failures: int
    active_seconds: float
    issues: list[str]
    reply: str
    preview: dict
    status: str
    summary: str


def initial_task(goal: str) -> TaskState:
    return dict(goal=goal, plan=[], role_index=0, decision={}, artifacts=[], observations=[],
                seen=[], calls=0, role_calls=0, model_calls=0, failures=0,
                active_seconds=0.0, issues=[], reply="", preview={}, status="running", summary="")


def exhausted(s):
    return (s["calls"] >= GLOBAL_CALLS or s["model_calls"] >= MODEL_CALLS
            or s["failures"] >= FAILURES or s["active_seconds"] >= ACTIVE_SECONDS)


def bounded(value, limit=CONTEXT_CHARS):
    """Clip individual leaves while preserving JSON structure and useful evidence IDs."""
    if isinstance(value, str):
        return value[:2000]
    if isinstance(value, list):
        out = []
        for item in value[:20]:
            candidate = bounded(item)
            if len(json.dumps([*out, candidate], ensure_ascii=False)) > limit:
                break
            out.append(candidate)
        return out
    if isinstance(value, dict):
        out = {}
        for key, item in list(value.items())[:30]:
            candidate = bounded(item)
            if len(json.dumps({**out, key: candidate}, ensure_ascii=False)) <= limit:
                out[key] = candidate
        return out
    return value


def evidence_ids(value):
    found = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"id", "chunk_id", "document_id", "job_id"} and isinstance(item, str):
                found.add(item)
            found.update(evidence_ids(item))
    elif isinstance(value, list):
        for item in value:
            found.update(evidence_ids(item))
    return found


class TaskGraph:
    def __init__(self, llm, executor, repository, checkpointer):
        self.llm, self.executor, self.repo = llm, executor, repository
        builder = StateGraph(TaskState)
        for name in ("coordinate", "decide", "tool", "question", "confirmation", "artifact", "finish"):
            builder.add_node(name, getattr(self, name))
        builder.add_edge(START, "coordinate")
        builder.add_conditional_edges("coordinate", lambda s: "decide" if s["plan"] else "finish")
        builder.add_conditional_edges("decide", self.route)
        builder.add_conditional_edges("tool", lambda s: "confirmation" if s["preview"] else "decide")
        builder.add_edge("question", "decide")
        builder.add_edge("confirmation", "decide")
        builder.add_conditional_edges("artifact", lambda s: "finish" if exhausted(s) or s["role_index"] >= len(s["plan"]) else "decide")
        builder.add_edge("finish", END)
        self.graph = builder.compile(checkpointer=checkpointer)

    async def model(self, s, schema, operation, payload, config):
        started = time.monotonic()
        replay_seconds = 0.0
        count = 0
        error = None
        result = None
        for attempt in range(2):
            if s["model_calls"] + count >= MODEL_CALLS:
                break
            key = f"model:{s['model_calls'] + count}"
            count += 1
            task_id = self.task_id(config)
            cached = await self.repo.begin_step(task_id, key, payload.get("agent", "coordinator"), operation)
            if cached is not None:
                replay_seconds += cached.get("active_seconds", 60.0)
                if cached.get("error"):
                    error = cached["error"]
                    if cached.get("format_error"):
                        continue
                    break
                result = schema.model_validate(cached["data"])
                break
            call_started = time.monotonic()
            format_error = False
            try:
                remaining = ACTIVE_SECONDS - s["active_seconds"] - (time.monotonic() - started)
                async with asyncio.timeout(max(0.001, min(60, remaining))):
                    raw = await self.llm.generate_json(
                        load_prompt("agent_tasks.txt"),
                        {"operation": operation, **payload, "schema": schema.model_json_schema(),
                         "format_retry": bool(attempt)},
                    )
                result = schema.model_validate(raw)
            except ValidationError:
                error = "模型决策格式无效"
                format_error = True
            except Exception:
                # Provider exceptions may contain credentials or full HTTP bodies.
                error = "模型调用失败，请检查模型配置后恢复任务"
            await self.repo.finish_step(task_id, key, {
                "data": result.model_dump() if result else {}, "error": None if result else error,
                "format_error": format_error, "active_seconds": time.monotonic() - call_started})
            if result is not None or not format_error:
                break
        changes = {"model_calls": s["model_calls"] + count,
                   "active_seconds": s["active_seconds"] + time.monotonic() - started + replay_seconds}
        if result is None:
            changes.update(failures=s["failures"] + 1, issues=[*s["issues"], error or "模型预算耗尽"])
        return result, changes

    async def coordinate(self, s: TaskState, config: RunnableConfig):
        plan, changes = await self.model(s, Plan, "agent_coordinate", {"goal": s["goal"]}, config)
        agents = list(dict.fromkeys(plan.agents)) if plan else []
        await self.repo.event(self.task_id(config), "plan", "routing", {"agents": agents})
        return {**changes, "plan": agents}

    async def decide(self, s: TaskState, config: RunnableConfig):
        if exhausted(s):
            return {"decision": {"action": "finish", "summary": "本阶段调用预算已用完。",
                                 "gaps": ["仍有信息未收集，请查看步骤结果。"]}}
        role = s["plan"][s["role_index"]]
        payload = {"goal": s["goal"], "agent": role, "reply": s["reply"],
                   "artifacts": bounded(s["artifacts"], 9000),
                   "observations": bounded(s["observations"], 10000),
                   "available_tools": tool_schemas(role) if s["role_calls"] < ROLE_CALLS else {}}
        decision, changes = await self.model(s, Decision, "agent_specialist", payload, config)
        return {**changes, "decision": decision.model_dump() if decision else
                {"action": "finish", "summary": "该阶段未完成，模型未返回有效结果。"}}

    @staticmethod
    def route(s):
        action = s["decision"].get("action")
        if action == "call_tool":
            if exhausted(s) or s["role_calls"] >= ROLE_CALLS:
                return "artifact"
            return "tool"
        if action == "ask_user":
            return "question"
        return "artifact"

    @staticmethod
    def task_id(config):
        return uuid.UUID(config["configurable"]["thread_id"])

    async def tool(self, s: TaskState, config: RunnableConfig):
        started = time.monotonic()
        role = s["plan"][s["role_index"]]
        name = s["decision"].get("tool") or ""
        arguments = s["decision"].get("arguments", {})
        task_id = self.task_id(config)
        user_id = uuid.UUID(config["configurable"]["user_id"])
        key = f"tool:{s['calls']}"
        fingerprint = json.dumps([role, name, arguments], sort_keys=True)
        preview = {}
        result = await self.repo.begin_step(task_id, key, role, name[:100])
        if result is None:
            try:
                spec, clean = validate_call(role, name, arguments)
                if fingerprint in s["seen"]:
                    raise ValueError("重复工具调用")
                if spec.effect == "local_write":
                    preview = await self.repo.preview(user_id, task_id, uuid.uuid5(task_id, key), clean)
                    result = {"tool": name, "data": {"preview": preview}, "error": None}
                else:
                    async with asyncio.timeout(max(0.001, ACTIVE_SECONDS - s["active_seconds"])):
                        result = await self.executor.read(user_id, role, name, clean, s["goal"])
                    result = bounded(result, 10000)
            except (ValueError, ValidationError):
                result = {"tool": name, "error": "工具未授权、参数无效或重复调用"}
            except Exception:
                result = {"tool": name, "error": "工具执行失败；未自动重试"}
            await self.repo.finish_step(task_id, key, result)
        preview = result.get("data", {}).get("preview", {})
        await self.repo.event(task_id, key, "tool", {"agent": role, "tool": name[:100],
                              "status": "failed" if result.get("error") else "complete"})
        return {"observations": [*s["observations"], result], "calls": s["calls"] + 1,
                "role_calls": s["role_calls"] + 1, "preview": preview,
                "seen": [*s["seen"], fingerprint],
                "failures": s["failures"] + bool(result.get("error")),
                "active_seconds": s["active_seconds"] + time.monotonic() - started}

    @staticmethod
    def question(s: TaskState):
        reply = interrupt({"kind": "question", "question": s["decision"].get("question") or "请补充目标职位或经历。"})
        return {"reply": str(reply["answer"])[:3000]}

    async def confirmation(self, s: TaskState, config: RunnableConfig):
        reply = interrupt({"kind": "confirmation", "preview": s["preview"]})
        preview_id = uuid.UUID(s["preview"]["id"])
        if reply.get("preview_id") != str(preview_id) or type(reply.get("approved")) is not bool:
            raise ValueError("确认与当前预览不匹配")
        result = await self.repo.confirm(uuid.UUID(config["configurable"]["user_id"]),
                                         self.task_id(config), preview_id, reply["approved"])
        return {"preview": {}, "observations": [*s["observations"],
                {"tool": "prepare_application", "data": result}]}

    async def artifact(self, s: TaskState, config: RunnableConfig):
        role = s["plan"][s["role_index"]]
        ids = evidence_ids(s["observations"]) | {item for a in s["artifacts"] for item in a["evidence"]}
        requested = s["decision"].get("evidence", [])
        evidence = [item for item in requested if item in ids]
        gaps = s["decision"].get("gaps", [])[:10]
        if len(evidence) != len(requested):
            gaps = [*gaps, "已移除无法验证的证据引用。"]
        if not evidence:
            gaps = [*gaps, "本阶段没有有效证据引用，建议需补充核实。"]
        selected_job_id = None
        for observation in s["observations"]:
            if observation.get("tool") == "get_job_detail":
                selected_job_id = observation.get("data", {}).get("job", {}).get("id")
        artifact = Artifact(agent=role, summary=s["decision"].get("summary") or "本阶段没有生成总结。",
                            evidence=evidence, gaps=gaps, selected_job_id=selected_job_id).model_dump(mode="json")
        await self.repo.event(self.task_id(config), f"artifact:{role}", "artifact", artifact)
        return {"artifacts": [*s["artifacts"], artifact], "role_index": s["role_index"] + 1,
                "observations": [], "role_calls": 0, "decision": {}, "reply": ""}

    @staticmethod
    def finish(s: TaskState):
        issues = list(s["issues"])
        if exhausted(s):
            issues.append("预算耗尽，返回已完成阶段与缺失信息。")
        summary = "\n\n".join(f"{a['agent']}：{a['summary']}" for a in s["artifacts"])
        return {"status": "complete", "issues": issues,
                "summary": summary or "未获得可用产物，请检查失败原因。"}
