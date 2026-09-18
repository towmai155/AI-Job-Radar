"""Bounded scenario evaluations: roles, permissions, citations, interrupts and budgets."""

import asyncio
import uuid

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from job_radar.agent_tasks.contracts import Plan
from job_radar.agent_tasks.graph import TaskGraph, initial_task
from job_radar.agent_tasks.registry import validate_call
from job_radar.llm.runtime import RuntimeModelGateway
from job_radar.llm.settings import ModelSettingsStore, RuntimeModelSettings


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

    async def preview(self, user_id, task_id, preview_id, arguments, *, tool):
        return {"id": str(preview_id), "tool": tool, "arguments": arguments, "status": "pending"}

    async def confirm(self, user_id, task_id, preview_id, approved):
        self.confirmations.append(approved)
        return {"id": str(preview_id), "status": "executed" if approved else "rejected"}


class Executor:
    def __init__(self):
        self.calls = []

    async def read(self, user_id, agent, name, arguments, goal, *, task_id, budget):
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


def test_job_analysis_commit_requires_the_resume_evidence_role_and_an_artifact():
    artifact_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    spec, args = validate_call(
        "resume_evidence", "save_job_analysis", {"job_id": job_id, "artifact_id": artifact_id}
    )
    assert spec.requires_confirmation is True
    assert args == {"job_id": job_id, "artifact_id": artifact_id}
    with pytest.raises(ValueError):
        validate_call("interview_prep", "save_job_analysis", {"job_id": job_id, "artifact_id": artifact_id})


@pytest.mark.parametrize("agent", ["interview_prep", "resume_evidence", "application_planner"])
def test_job_capture_summaries_are_readable_by_every_specialist(agent):
    spec, arguments = validate_call(agent, "list_job_captures", {"limit": 8})
    assert spec.effect == "read"
    assert arguments == {"limit": 8, "include_ignored": False}
    with pytest.raises(ValueError):
        validate_call(agent, "list_job_captures", {"limit": 21})


def test_mock_interview_tools_are_session_scoped_and_do_not_require_confirmation():
    job_id = str(uuid.uuid4())
    spec, args = validate_call(
        "interview_prep",
        "start_mock_interview",
        {"job_id": job_id, "mode": "hybrid", "max_questions": 3},
    )
    assert spec.effect == "local_write"
    assert spec.requires_confirmation is False
    assert spec.counts_toward_role_budget is False
    assert args["job_id"] == job_id
    session_spec, session_args = validate_call(
        "interview_prep", "answer_mock_interview",
        {"session_id": str(uuid.uuid4()), "answer": "我负责了接口设计和测试。"},
    )
    assert session_spec.counts_toward_role_budget is False
    assert session_args["answer"] == "我负责了接口设计和测试。"
    with pytest.raises(ValueError):
        validate_call("resume_evidence", "start_mock_interview", {"job_id": job_id})


async def test_role_budget_stops_endless_calls_and_returns_partial_summary():
    class Model:
        async def generate_json(self, system_prompt, payload, *, budget=None):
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
        async def generate_json(self, system_prompt, payload, *, budget=None):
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
        async def generate_json(self, system_prompt, payload, *, budget=None):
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
        async def generate_json(self, system_prompt, payload, *, budget=None):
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
        async def generate_json(self, system_prompt, payload, *, budget=None):
            self.calls += 1
            return {"invalid": True}
    model = Model()
    graph, config, _, _, _ = build(model)
    result = await graph.ainvoke(initial_task("准备面试"), config)
    assert model.calls == 2
    assert result["status"] == "complete"
    assert result["issues"]


async def test_specialist_timeout_uses_existing_radar_evidence(monkeypatch):
    job_id = str(uuid.uuid4())

    class Model:
        async def generate_json(self, system_prompt, payload, *, budget=None):
            if payload["operation"] == "agent_coordinate":
                return {"agents": ["resume_evidence"]}
            if not payload["observations"]:
                return {
                    "action": "call_tool",
                    "tool": "list_job_captures",
                    "arguments": {"limit": 3},
                }
            await asyncio.Event().wait()

    class RadarExecutor(Executor):
        async def read(self, user_id, agent, name, arguments, goal, *, task_id, budget):
            self.calls.append((agent, name, arguments))
            return {
                "tool": "list_job_captures",
                "data": {
                    "captures": [
                        {
                            "job_id": job_id,
                            "job_title": "AI Agent 开发实习",
                            "company": "示例科技",
                            "match_score": 74,
                            "composite_score": 79,
                            "job_tags": ["python", "langgraph"],
                            "recommendation": "值得关注，优先准备 Agent 工具调用。",
                        }
                    ]
                },
            }

    monkeypatch.setattr("job_radar.agent_tasks.graph.MODEL_CALL_TIMEOUT_SECONDS", 0.01)
    repo, executor, saver = Repository(), RadarExecutor(), InMemorySaver()
    graph = TaskGraph(Model(), executor, repo, saver).graph
    config = {
        "configurable": {"thread_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4())},
        "recursion_limit": 100,
    }

    result = await graph.ainvoke(initial_task("从岗位雷达选 3 个岗位"), config)

    assert result["status"] == "complete"
    assert any("模型响应超过" in issue for issue in result["issues"])
    assert "示例科技 · AI Agent 开发实习" in result["summary"]
    assert "降级摘要" in result["summary"]
    assert result["artifacts"][0]["evidence"] == [job_id]
    assert result["traces"][-1]["error"].startswith("模型响应超过")


@pytest.mark.parametrize("responses,remaining,success,expected_calls", [
    (["not JSON", '{"agents": ["interview_prep"]}'], 24, True, 2),
    (['{"invalid": true}', '{"agents": ["interview_prep"]}'], 24, True, 2),
    (["not JSON", '{"invalid": true}'], 24, False, 2),
    (["not JSON", "still not JSON"], 24, False, 2),
    (["not JSON"], 1, False, 1),
    (['{"agents": ["interview_prep"]}'], 1, True, 1),
    ([], 0, False, 0),
])
async def test_real_gateway_repairs_within_task_budget_and_replays_usage(
    tmp_path, responses, remaining, success, expected_calls,
):
    calls = []

    def handler(request):
        content = responses[len(calls)]
        calls.append(request)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 6, "total_tokens": 17},
        })

    store = ModelSettingsStore(str(tmp_path / "models.json"))
    store.save(RuntimeModelSettings(
        chat_provider="custom", chat_base_url="https://provider.test/v1", chat_model="chat",
    ))
    gateway = RuntimeModelGateway(store, client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    repo = Repository()
    task = TaskGraph(gateway, Executor(), repo, InMemorySaver())
    config = {"configurable": {"thread_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4())}}
    state = initial_task("准备面试")
    state["model_calls"] = 24 - remaining
    try:
        result, changes = await task.model(state, Plan, "agent_coordinate", {}, config)
        assert (result is not None) is success
        assert len(calls) == expected_calls
        assert changes["model_calls"] == state["model_calls"] + expected_calls
        assert sum(item["tokens"] or 0 for item in changes["traces"]) == expected_calls * 17
        assert sum(item["input_tokens"] or 0 for item in changes["traces"]) == expected_calls * 11
        assert sum(item["output_tokens"] or 0 for item in changes["traces"]) == expected_calls * 6
        if remaining == 1 and not success:
            assert "预算耗尽" in changes["issues"][0]

        replay, recovered = await task.model(state, Plan, "agent_coordinate", {}, config)
        assert replay == result
        assert recovered["model_calls"] == changes["model_calls"]
        assert len(calls) == expected_calls
    finally:
        await gateway.close()


async def test_agent_task_automatically_injects_relevant_memory_context():
    class MemoryRecall:
        async def recall_for_agent(self, user_id, query):
            return [{
                "id": str(uuid.uuid4()),
                "kind": "preference",
                "content": "理想城市是上海，优先考虑上海及周边岗位。",
            }]

    class Model:
        def __init__(self):
            self.payloads = []

        async def generate_json(self, system_prompt, payload, *, budget=None):
            self.payloads.append(payload)
            if payload["operation"] == "agent_coordinate":
                return {"agents": ["application_planner"]}
            return {"action": "finish", "summary": "已根据长期偏好完成规划。"}

    repo, executor, saver = Repository(), Executor(), InMemorySaver()
    model = Model()
    graph = TaskGraph(
        model, executor, repo, saver, memory_recall=MemoryRecall()
    ).graph
    result = await graph.ainvoke(
        initial_task("筛选适合我的 AI Agent 岗位"),
        {"configurable": {"thread_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4())}},
    )

    assert result["memory_context"][0]["content"].startswith("理想城市是上海")
    assert result["artifacts"][0]["summary"] == "已根据长期偏好完成规划。"
    assert model.payloads[0]["memory_context"] == result["memory_context"]
    assert all(payload["memory_context"] for payload in model.payloads)
    assert result["traces"]
    assert result["traces"][0]["kind"] == "model"
    assert result["traces"][0]["input_chars"] > 0
