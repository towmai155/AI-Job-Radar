"""Strict contracts shared by orchestration, tools and HTTP."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["interview_prep", "resume_evidence", "application_planner"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class EmptyArgs(Contract):
    pass


class JobArgs(Contract):
    job_id: uuid.UUID


class SearchArgs(Contract):
    query: str = Field(min_length=2, max_length=1000)


class DraftArgs(JobArgs):
    content: str = Field(min_length=1, max_length=8000)
    reason: str = Field(min_length=1, max_length=600)


class ToolOutput(Contract):
    tool: str
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class Artifact(Contract):
    agent: Role
    summary: str = Field(max_length=6000)
    evidence: list[str] = Field(default_factory=list, max_length=12)
    gaps: list[str] = Field(default_factory=list, max_length=12)
    selected_job_id: uuid.UUID | None = None


class Plan(Contract):
    agents: list[Role] = Field(min_length=1, max_length=3)


class Decision(Contract):
    action: Literal["call_tool", "ask_user", "finish"]
    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    question: str = Field(default="", max_length=600)
    summary: str = Field(default="", max_length=6000)
    evidence: list[str] = Field(default_factory=list, max_length=12)
    gaps: list[str] = Field(default_factory=list, max_length=12)


class StartTask(Contract):
    user_id: uuid.UUID
    request_id: uuid.UUID
    goal: str = Field(min_length=2, max_length=3000)
    conversation_id: uuid.UUID | None = None


class ResumeTask(Contract):
    user_id: uuid.UUID
    request_id: uuid.UUID
    interrupt_id: str | None = Field(default=None, max_length=200)
    answer: str = Field(default="", max_length=3000)
    preview_id: uuid.UUID | None = None
    approved: bool | None = None


class PreviewView(Contract):
    id: uuid.UUID
    tool: str
    arguments: DraftArgs
    status: Literal["pending", "executed", "expired", "rejected"]
    expires_at: datetime
    reversible: bool
    result: dict[str, Any]


class PendingView(Contract):
    id: str
    kind: Literal["question", "confirmation"]
    question: str | None = None
    preview: PreviewView | None = None


class BudgetView(Contract):
    tool_calls: int
    tool_limit: int
    role_calls: int
    role_limit: int
    model_calls: int
    model_limit: int
    failures: int
    active_seconds: float


class TaskResultView(Contract):
    summary: str = ""
    error: str | None = None
    artifacts: list[Artifact] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    pending: list[PendingView] = Field(default_factory=list)
    budget: BudgetView | None = None


class StepView(Contract):
    agent: str
    tool: str
    status: str
    result: dict[str, Any]


class EventView(Contract):
    kind: str
    detail: dict[str, Any]
    created_at: datetime


class TaskListView(Contract):
    id: uuid.UUID
    goal: str
    status: Literal["running", "waiting_user", "complete", "failed"]
    conversation_id: uuid.UUID | None
    result: TaskResultView
    created_at: datetime


class TaskView(TaskListView):
    steps: list[StepView]
    events: list[EventView]
    previews: list[PreviewView]
