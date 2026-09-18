"""Bounded LangGraph loop for interview preparation.

The model decides one allowed action per turn. Python validates that action,
executes it, and feeds the result back into the next decision turn.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable
from typing import Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from job_radar.agent_tasks.registry import validate_call
from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.llm.budget import TaskBudgetContext
from job_radar.llm.port import LLMPort
from job_radar.llm.prompts import load_prompt
from job_radar.rag.service import RagService
from job_radar.rag.tools import ReadOnlyQaTools

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]
MAX_TOOL_CALLS = 6
ALLOWED_TOOLS = frozenset({"list_jobs", "get_job_detail", "get_profile", "search_knowledge"})


class AgentState(TypedDict):
    goal: str
    messages: list[dict[str, str]]
    tool_results: list[dict[str, object]]
    seen_calls: list[str]
    tool_call_count: int
    selected_job_id: str | None
    decision: dict[str, object]
    pending_question: str | None
    answer: str
    citations: list[dict[str, object]]
    issues: list[str]
    status: str
    last_reply_token: str | None
    assistant_message_id: str | None


class _Decision(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    action: Literal["call_tool", "ask_user", "finish"]
    tool: str | None = None
    arguments: dict[str, str] = Field(default_factory=dict)
    question: str | None = Field(default=None, max_length=600)
    answer: str | None = Field(default=None, max_length=8_000)
    cited_chunk_ids: list[str] = Field(default_factory=list, max_length=8)
    insufficient_evidence: bool = False


class InterviewPrepTools:
    """A deliberately small tool surface for the first Agent use case."""

    def __init__(self, uow_factory: UnitOfWorkFactory, rag: RagService) -> None:
        self._read_tools = ReadOnlyQaTools(uow_factory)
        self._rag = rag

    async def execute(
        self, user_id: uuid.UUID, name: str, arguments: dict[str, str], goal: str, *, budget: TaskBudgetContext | None = None
    ) -> dict[str, object]:
        _, arguments = validate_call("interview_prep", name, arguments)
        if name == "list_jobs":
            return await self._read_tools.list_jobs(user_id)
        if name == "get_job_detail":
            return await self._read_tools.get_job_detail(user_id, arguments.get("job_id", ""))
        if name == "get_profile":
            return await self._read_tools.get_profile(user_id)
        if name == "search_knowledge":
            query = arguments.get("query", "").strip() or goal
            if not 2 <= len(query) <= 1_000:
                return {"tool": name, "error": "invalid query"}
            result = await self._rag.search(
                user_id,
                query,
                document_types=(
                    "resume",
                    "project",
                    "interview_question",
                    "interview_review",
                    "technical_knowledge",
                    "career_guide",
                ),
                top_k=5,
                budget=budget,
            )
            return {
                "tool": name,
                "query": query,
                "hits": [
                    {
                        "chunk_id": str(hit.chunk_id),
                        "document_id": str(hit.document_id),
                        "document_type": hit.document_type,
                        "title": str(hit.metadata.get("title", "本地知识")),
                        "content": hit.content,
                        "score": hit.score,
                        "metadata": hit.metadata,
                    }
                    for hit in result.hits
                ],
            }
        return {"tool": name, "error": "tool not allowed"}


class InterviewPrepGraph:
    def __init__(self, llm: LLMPort, tools: InterviewPrepTools, checkpointer=None) -> None:
        self._llm = llm
        self._tools = tools
        self._persistent = checkpointer is not None
        builder = StateGraph(AgentState)
        builder.add_node("decide", self._decide)
        builder.add_node("execute_tool", self._execute_tool)
        builder.add_node("ask_user", self._ask_user)
        builder.add_node("finish", self._finish)
        builder.add_edge(START, "decide")
        builder.add_conditional_edges("decide", self._route_decision)
        builder.add_edge("execute_tool", "decide")
        builder.add_conditional_edges("ask_user", lambda s: "decide" if s["status"] == "running" else END)
        builder.add_edge("finish", END)
        self._graph = builder.compile(checkpointer=checkpointer)

    async def run(self, state: AgentState, user_id: uuid.UUID) -> AgentState:
        # Runtime-only identity is kept out of the persisted graph state.
        result = await self._graph.ainvoke(state, {"configurable": {"user_id": str(user_id)}})
        return result

    async def run_persisted(self, state, user_id, run_id, database_url, answer=None):
        from job_radar.agent_tasks.checkpoints import postgres_checkpointer

        async with postgres_checkpointer(database_url) as saver:
            graph = InterviewPrepGraph(self._llm, self._tools, saver)._graph
            config = {"configurable": {"thread_id": str(run_id), "user_id": str(user_id)}}
            snapshot = await graph.aget_state(config)
            value = state if not snapshot.values else None
            if snapshot.interrupts and answer is not None:
                value = Command(resume={snapshot.interrupts[0].id: answer})
            if value is not None or (snapshot.next and not snapshot.interrupts):
                await graph.ainvoke(value, config, durability="sync")
            snapshot = await graph.aget_state(config)
            result = dict(snapshot.values)
            if snapshot.interrupts:
                result.update(status="waiting_user", pending_question=snapshot.interrupts[0].value["question"])
            return result

    async def _decide(self, state: AgentState, config: RunnableConfig) -> dict[str, object]:
        if state["tool_call_count"] >= MAX_TOOL_CALLS:
            return {
                "decision": {
                    "action": "finish",
                    "answer": "已达到本次面试准备的信息收集上限。请根据已获得的职位与资料继续准备；缺失的信息需要你补充。",
                    "cited_chunk_ids": [],
                    "insufficient_evidence": True,
                },
                "issues": [*state["issues"], "已达到工具调用上限。"],
            }
        raw = await self._llm.generate_json(
            load_prompt("interview_prep_agent.txt"),
            {
                "operation": "interview_prep_decide",
                "goal": state["goal"],
                "messages": state["messages"][-6:],
                "selected_job_id": state["selected_job_id"],
                "tool_results": state["tool_results"],
                "tool_call_count": state["tool_call_count"],
                "max_tool_calls": MAX_TOOL_CALLS,
                "available_tools": {
                    "list_jobs": {"arguments": {}},
                    "get_job_detail": {"arguments": {"job_id": "UUID from list_jobs"}},
                    "get_profile": {"arguments": {}},
                    "search_knowledge": {"arguments": {"query": "string"}},
                },
                "expected_output": {
                    "action": "call_tool | ask_user | finish",
                    "tool": "string or null",
                    "arguments": {},
                    "question": "string",
                    "answer": "string",
                    "cited_chunk_ids": ["chunk UUID"],
                    "insufficient_evidence": "boolean",
                },
            },
        )
        try:
            decision = _Decision.model_validate(raw)
        except ValidationError:
            return {
                "decision": {"action": "finish", "answer": "模型没有返回可执行的下一步。"},
                "issues": [*state["issues"], "模型决策格式无效。"],
            }
        return {"decision": decision.model_dump()}

    @staticmethod
    def _route_decision(state: AgentState) -> Literal["execute_tool", "ask_user", "finish"]:
        action = state["decision"].get("action")
        if action == "ask_user":
            return "ask_user"
        if action == "call_tool":
            name = state["decision"].get("tool")
            arguments = state["decision"].get("arguments", {})
            if (
                not isinstance(name, str)
                or name not in ALLOWED_TOOLS
                or not isinstance(arguments, dict)
            ):
                return "finish"
            fingerprint = f"{name}:{json.dumps(arguments, ensure_ascii=False, sort_keys=True)}"
            if fingerprint in state["seen_calls"]:
                return "finish"
            return "execute_tool"
        return "finish"

    async def _execute_tool(self, state: AgentState, config: RunnableConfig) -> dict[str, object]:
        user_id = uuid.UUID(str(config["configurable"]["user_id"]))
        name = str(state["decision"].get("tool", ""))
        arguments = state["decision"].get("arguments", {})
        if name not in ALLOWED_TOOLS or not isinstance(arguments, dict):
            return {"issues": [*state["issues"], "模型请求了不允许的工具。"]}
        clean_arguments = {str(key): str(value) for key, value in arguments.items()}
        fingerprint = f"{name}:{json.dumps(clean_arguments, ensure_ascii=False, sort_keys=True)}"
        try:
            spec, clean_arguments = validate_call("interview_prep", name, clean_arguments)
            async with asyncio.timeout(spec.timeout_seconds):
                result = await self._tools.execute(user_id, name, clean_arguments, state["goal"])
        except (ValueError, TimeoutError):
            result = {"tool": name, "error": "工具参数无效或调用超时。"}
        selected_job_id = state["selected_job_id"]
        if name == "get_job_detail" and isinstance(result.get("job"), dict):
            candidate = result["job"].get("id")
            if isinstance(candidate, str):
                selected_job_id = candidate
        return {
            "tool_results": [*state["tool_results"], result],
            "seen_calls": [*state["seen_calls"], fingerprint],
            "tool_call_count": state["tool_call_count"] + 1,
            "selected_job_id": selected_job_id,
            "status": "running",
        }

    def _ask_user(self, state: AgentState) -> dict[str, object]:
        question = str(state["decision"].get("question") or "").strip()
        if not question:
            question = "为了继续准备面试，请补充你想准备的已导入职位。"
        if self._persistent:
            answer = interrupt({"kind": "question", "question": question[:600]})
            return {"messages": [*state["messages"], {"role": "user", "content": str(answer)[:3000]}],
                    "pending_question": None, "decision": {}, "status": "running"}
        return {"pending_question": question[:600], "status": "waiting_user"}

    @staticmethod
    def _finish(state: AgentState) -> dict[str, object]:
        decision = state["decision"]
        answer = str(decision.get("answer") or "").strip()
        issues = list(state["issues"])
        if decision.get("action") == "call_tool":
            issues.append("模型重复请求了相同工具，已停止本次执行。")
        if not answer:
            answer = "当前信息不足以继续生成面试准备建议。请补充目标职位或相关经历后再试。"
            issues.append("模型没有给出最终建议。")
        citation_by_id: dict[str, dict[str, object]] = {}
        for tool_result in state["tool_results"]:
            if tool_result.get("tool") != "search_knowledge":
                continue
            hits = tool_result.get("hits")
            if isinstance(hits, list):
                for hit in hits:
                    if isinstance(hit, dict) and isinstance(hit.get("chunk_id"), str):
                        citation_by_id[hit["chunk_id"]] = hit
        cited_ids = decision.get("cited_chunk_ids", [])
        citations = [citation_by_id[item] for item in cited_ids if item in citation_by_id]
        if cited_ids and len(citations) != len(set(cited_ids)):
            issues.append("模型返回了无法验证的知识引用，已移除。")
        return {
            "answer": answer,
            "citations": citations,
            "issues": list(dict.fromkeys(issues)),
            "pending_question": None,
            "status": "complete",
        }


def initial_state(goal: str) -> AgentState:
    return {
        "goal": goal,
        "messages": [{"role": "user", "content": goal}],
        "tool_results": [],
        "seen_calls": [],
        "tool_call_count": 0,
        "selected_job_id": None,
        "decision": {},
        "pending_question": None,
        "answer": "",
        "citations": [],
        "issues": [],
        "status": "running",
        "last_reply_token": None,
        "assistant_message_id": None,
    }
