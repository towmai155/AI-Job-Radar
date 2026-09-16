"""Immutable tool policy: identity and permissions never come from model arguments."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel

from job_radar.agent_tasks.contracts import DraftArgs, EmptyArgs, JobArgs, SearchArgs, ToolOutput


@dataclass(frozen=True)
class ToolSpec:
    name: str
    schema: type[BaseModel]
    allowed_agents: frozenset[str]
    effect: Literal["read", "local_write", "external_effect"] = "read"
    requires_confirmation: bool = False
    idempotency: str = "read"
    timeout_seconds: int = 30
    max_retries: int = 0
    output_schema: type[BaseModel] = ToolOutput


ALL_ROLES = frozenset({"interview_prep", "resume_evidence", "application_planner"})
REGISTRY = MappingProxyType({spec.name: spec for spec in (
    ToolSpec("list_jobs", EmptyArgs, ALL_ROLES),
    ToolSpec("get_job_detail", JobArgs, ALL_ROLES),
    ToolSpec("get_profile", EmptyArgs, ALL_ROLES),
    ToolSpec("search_knowledge", SearchArgs, frozenset({"interview_prep", "resume_evidence"})),
    ToolSpec("list_applications", EmptyArgs, frozenset({"application_planner"})),
    ToolSpec("list_job_analyses", EmptyArgs, ALL_ROLES),
    ToolSpec("list_interview_reports", EmptyArgs, frozenset({"interview_prep", "resume_evidence"})),
    ToolSpec("list_memories", EmptyArgs, ALL_ROLES),
    ToolSpec("prepare_application", DraftArgs, frozenset({"application_planner"}),
             "local_write", True, "preview_id"),
)})


def validate_call(agent: str, name: str, arguments: dict) -> tuple[ToolSpec, dict]:
    spec = REGISTRY.get(name)
    if spec is None or agent not in spec.allowed_agents or spec.effect == "external_effect":
        raise ValueError("工具未授权")
    return spec, spec.schema.model_validate(arguments).model_dump(mode="json")


def tool_schemas(agent: str) -> dict:
    return {name: spec.schema.model_json_schema() for name, spec in REGISTRY.items()
            if agent in spec.allowed_agents and spec.effect != "external_effect"}


class ToolExecutor:
    def __init__(self, interview_tools, applications, read_tools=None) -> None:
        self._interview = interview_tools
        self._applications = applications
        self._read_tools = read_tools

    async def read(self, user_id: uuid.UUID, agent: str, name: str, arguments: dict, goal: str) -> dict:
        spec, clean = validate_call(agent, name, arguments)
        if spec.effect != "read":
            raise ValueError("写入必须通过已确认预览执行")
        # No automatic retries in the first release. Every attempt consumes budget.
        async with asyncio.timeout(spec.timeout_seconds):
            if name in {"list_job_analyses", "list_interview_reports", "list_memories"}:
                data = await getattr(self._read_tools, name)(user_id)
            elif name == "list_applications":
                records = await self._applications.list_for_user(user_id, limit=20)
                data = {"applications": [{"id": str(r.id), "job_id": str(r.job_id),
                         "status": str(r.status), "draft": r.draft} for r in records]}
            else:
                data = await self._interview.execute(user_id, name, clean, goal)
        error = data.pop("error", None)
        return ToolOutput(tool=name, data=data, error=str(error) if error else None).model_dump()
