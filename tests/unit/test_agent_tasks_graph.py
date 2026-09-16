"""Bounded scenario evaluations: roles, permissions, citations, interrupts and budgets."""

import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from job_radar.agent_tasks.graph import TaskGraph, initial_task
from job_radar.agent_tasks.registry import validate_call


class Repository:
    def __init__(self):
        self.steps = {}
        self.events = []
        self.confirmations = []

    async def event(self, *args):
        self.events.append(args)

    async def begin_step(self, task_id, key, agent, tool):
        return self.steps.get(key)

    async def finish_step(self, task_id, key, result):
        self.steps[key] = result

    async def preview(self, user_id, task_id, preview_id, arguments):
        return {"id": str(preview_id), "arguments": arguments, "status": "pending"}

    async def confirm(self, user_id, task_id, preview_id, approved):
        self.confirmations.append(approved)
        return {"id": str(preview_id), "status": "executed" if approved else "rejected"}


class Executor:
    def __init__(self):
        self.calls = []

    async def read(self, user_id, agent, name, arguments, goal):
        self.calls.append((agent, name, arguments))
        return {"tool": name, "data": {"id": "verified-id"}}


def build(model):
    repo, executor, saver = Repository(), Executor(), InMemorySaver()
    graph = TaskGraph(model, executor, repo, saver).graph
    config = {"configurable": {"thread_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4())}, "recursion_limit": 100}
    return graph, config, repo, executor, saver


@pytest.mark.parametrize("agent,tool,args", [
    ("coordinator", "list_jobs", {}),
    ("interview_prep", "prepare_application", {}),
    ("resume_evidence", "list_applications", {}),
    ("application_planner", "search_knowledge", {"query": "test"}),
    ("interview_prep", "list_jobs", {"user_id": str(uuid.uuid4())}),
    ("application_planner", "send_message", {}),
])
def test_tool_policy_cannot_be_overridden(agent, tool, args):
    with pytest.raises(ValueError):
        validate_call(agent, tool, args)


async def test_role_budget_stops_endless_calls_and_returns_partial_summary():
    class Model:
        async def generate_json(self, system_prompt, payload):
            if payload["operation"] == "agent_coordinate":
                return {"agents": ["interview_prep", "resume_evidence"]}
            return {"action": "call_tool", "tool": "search_knowledge", "arguments": {"query": str(uuid.uuid4())}}
    graph, config, _, executor, _ = build(Model())
    result = await graph.ainvoke(initial_task("准备面试"), config)
    assert result["status"] == "complete"
    assert len(executor.calls) == 8
    assert len(result["artifacts"]) == 2
    assert result["calls"] == 8


async def test_failure_budget_denies_model_requests_without_executing():
    class Model:
        async def generate_json(self, system_prompt, payload):
            if payload["operation"] == "agent_coordinate":
                return {"agents": ["interview_prep"]}
            return {"action": "call_tool", "tool": "prepare_application"}
    graph, config, _, executor, _ = build(Model())
    result = await graph.ainvoke(initial_task("准备面试"), config)
    assert executor.calls == []
    assert result["failures"] == 3
    assert result["status"] == "complete"


async def test_only_validated_citation_ids_reach_artifacts():
    class Model:
        async def generate_json(self, system_prompt, payload):
            if payload["operation"] == "agent_coordinate":
                return {"agents": ["resume_evidence"]}
            if not payload["observations"]:
                return {"action": "call_tool", "tool": "get_profile"}
            return {"action": "finish", "summary": "结果", "evidence": ["verified-id", "fabricated"]}
    graph, config, _, _, _ = build(Model())
    result = await graph.ainvoke(initial_task("整理证据"), config)
    assert result["artifacts"][0]["evidence"] == ["verified-id"]
    assert any("无法验证" in gap for gap in result["artifacts"][0]["gaps"])


async def test_confirmation_interrupt_never_writes_before_resume():
    class Model:
        async def generate_json(self, system_prompt, payload):
            if payload["operation"] == "agent_coordinate":
                return {"agents": ["application_planner"]}
            if not payload["observations"]:
                return {"action": "call_tool", "tool": "prepare_application", "arguments": {
                    "job_id": str(uuid.uuid4()), "content": "本地草稿", "reason": "核对"}}
            return {"action": "finish", "summary": "已处理预览"}
    model = Model()
    graph, config, repo, executor, saver = build(model)
    waiting = await graph.ainvoke(initial_task("整理草稿"), config)
    assert repo.confirmations == []
    pending = waiting["__interrupt__"][0]
    # A new graph instance resumes the saved node, without re-running the model/tool.
    restarted = TaskGraph(model, executor, repo, saver).graph
    result = await restarted.ainvoke(Command(resume={pending.id: {
        "preview_id": pending.value["preview"]["id"], "approved": False}}), config)
    assert result["status"] == "complete"
    assert repo.confirmations == [False]


async def test_format_repair_is_attempted_only_once():
    class Model:
        calls = 0
        async def generate_json(self, system_prompt, payload):
            self.calls += 1
            return {"invalid": True}
    model = Model()
    graph, config, _, _, _ = build(model)
    result = await graph.ainvoke(initial_task("准备面试"), config)
    assert model.calls == 2
    assert result["status"] == "complete"
    assert result["issues"]
