"""Bounded Agent-loop tests without a database or network provider."""

from __future__ import annotations

import uuid

import pytest

from job_radar.interview_prep.graph import InterviewPrepGraph, initial_state
from job_radar.llm.deterministic import DeterministicModel


class FakeTools:
    def __init__(self, jobs: list[dict[str, str]]) -> None:
        self.jobs = jobs
        self.calls: list[tuple[str, dict[str, str]]] = []

    async def execute(
        self, user_id: uuid.UUID, name: str, arguments: dict[str, str], goal: str
    ) -> dict[str, object]:
        self.calls.append((name, arguments))
        if name == "list_jobs":
            return {"tool": name, "jobs": self.jobs}
        if name == "get_job_detail":
            job = next(item for item in self.jobs if item["id"] == arguments["job_id"])
            return {
                "tool": name,
                "job": {
                    **job,
                    "requirements": ["Python", "FastAPI"],
                    "responsibilities": ["开发 API"],
                },
            }
        if name == "get_profile":
            return {"tool": name, "profile": {"skills": ["Python", "FastAPI"]}}
        if name == "search_knowledge":
            return {
                "tool": name,
                "hits": [
                    {
                        "chunk_id": "a23c0341-2972-4ab5-bddc-b84e96e5358c",
                        "document_id": "a23c0341-2972-4ab5-bddc-b84e96e5358d",
                        "document_type": "technical_knowledge",
                        "title": "FastAPI 笔记",
                        "content": "FastAPI 依赖注入示例。",
                        "score": 0.9,
                        "metadata": {},
                    }
                ],
            }
        raise AssertionError(f"unexpected tool {name}")


@pytest.mark.asyncio
async def test_agent_observes_tools_then_finishes() -> None:
    jobs = [{"id": str(uuid.uuid4()), "title": "Python 后端实习", "company": "示例公司"}]
    tools = FakeTools(jobs)
    agent = InterviewPrepGraph(DeterministicModel(), tools)  # type: ignore[arg-type]

    result = await agent.run(initial_state("准备 Python 后端实习面试"), uuid.uuid4())

    assert result["status"] == "complete"
    assert [name for name, _ in tools.calls] == [
        "list_jobs",
        "get_job_detail",
        "get_profile",
        "search_knowledge",
    ]
    assert result["tool_call_count"] == 4
    assert "岗位重点" in result["answer"]
    assert result["citations"][0]["title"] == "FastAPI 笔记"


@pytest.mark.asyncio
async def test_agent_pauses_then_resumes_with_new_user_information() -> None:
    jobs = [
        {"id": str(uuid.uuid4()), "title": "Python 后端实习", "company": "示例公司"},
        {"id": str(uuid.uuid4()), "title": "数据分析实习", "company": "另一公司"},
    ]
    tools = FakeTools(jobs)
    agent = InterviewPrepGraph(DeterministicModel(), tools)  # type: ignore[arg-type]
    user_id = uuid.uuid4()
    waiting = await agent.run(initial_state("帮我准备面试"), user_id)

    assert waiting["status"] == "waiting_user"
    assert "请确认" in str(waiting["pending_question"])
    assert tools.calls == [("list_jobs", {})]

    waiting["messages"].append({"role": "user", "content": "我选择 Python 后端实习"})
    waiting["pending_question"] = None
    waiting["status"] = "running"
    resumed = await agent.run(waiting, user_id)

    assert resumed["status"] == "complete"
    assert [name for name, _ in tools.calls] == [
        "list_jobs",
        "get_job_detail",
        "get_profile",
        "search_knowledge",
    ]


@pytest.mark.asyncio
async def test_agent_stops_a_repeated_tool_call() -> None:
    class RepeatingModel:
        async def generate_json(
            self, system_prompt: str, payload: dict[str, object]
        ) -> dict[str, object]:
            return {"action": "call_tool", "tool": "list_jobs", "arguments": {}}

    tools = FakeTools([])
    agent = InterviewPrepGraph(RepeatingModel(), tools)  # type: ignore[arg-type]

    result = await agent.run(initial_state("帮我准备面试"), uuid.uuid4())

    assert result["status"] == "complete"
    assert len(tools.calls) == 1
    assert any("重复" in item for item in result["issues"])


@pytest.mark.asyncio
async def test_agent_accepts_null_fields_not_used_by_a_tool_call() -> None:
    class NullFieldsModel:
        async def generate_json(
            self, system_prompt: str, payload: dict[str, object]
        ) -> dict[str, object]:
            results = payload.get("tool_results", [])
            if not results:
                return {
                    "action": "call_tool",
                    "tool": "list_jobs",
                    "arguments": {},
                    "question": None,
                    "answer": None,
                    "cited_chunk_ids": [],
                    "insufficient_evidence": False,
                }
            return {
                "action": "ask_user",
                "tool": None,
                "arguments": {},
                "question": "请确认目标职位。",
                "answer": None,
                "cited_chunk_ids": [],
                "insufficient_evidence": False,
            }

    tools = FakeTools(
        [
            {"id": str(uuid.uuid4()), "title": "职位一", "company": "示例公司"},
            {"id": str(uuid.uuid4()), "title": "职位二", "company": "示例公司"},
        ]
    )
    result = await InterviewPrepGraph(NullFieldsModel(), tools).run(  # type: ignore[arg-type]
        initial_state("帮我准备面试"), uuid.uuid4()
    )

    assert result["status"] == "waiting_user"
    assert tools.calls == [("list_jobs", {})]


@pytest.mark.asyncio
async def test_agent_removes_unknown_citation_ids() -> None:
    class InvalidCitationModel(DeterministicModel):
        async def generate_json(
            self, system_prompt: str, payload: dict[str, object]
        ) -> dict[str, object]:
            result = await super().generate_json(system_prompt, payload)
            if (
                payload.get("operation") == "interview_prep_decide"
                and result.get("action") == "finish"
            ):
                result["cited_chunk_ids"] = ["missing"]
            return result

    jobs = [{"id": str(uuid.uuid4()), "title": "Python 后端实习", "company": "示例公司"}]
    result = await InterviewPrepGraph(InvalidCitationModel(), FakeTools(jobs)).run(
        initial_state("准备 Python 后端实习面试"), uuid.uuid4()
    )

    assert result["citations"] == []
    assert any("无法验证" in item for item in result["issues"])
