"""Strict contracts shared by orchestration, tools and HTTP."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from job_radar.interviews.domain import InterviewMode

Role = Literal["interview_prep", "resume_evidence", "application_planner"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class EmptyArgs(Contract):
    pass


class JobArgs(Contract):
    job_id: uuid.UUID


class ResumeOptimizationArgs(JobArgs):
    resume_document_id: uuid.UUID


class SaveJobAnalysisArgs(JobArgs):
    artifact_id: uuid.UUID


class SearchArgs(Contract):
    query: str = Field(min_length=2, max_length=1000)


class ListJobCapturesArgs(Contract):
    limit: int = Field(default=10, ge=1, le=20)
    include_ignored: bool = False


class DraftArgs(JobArgs):
    content: str = Field(min_length=1, max_length=8000)
    reason: str = Field(min_length=1, max_length=600)


class StartMockInterviewArgs(Contract):
    """Arguments for starting an internal, resumable mock interview."""

    job_id: uuid.UUID | None = None
    target_role: str | None = Field(default=None, min_length=1, max_length=240)
    mode: InterviewMode = InterviewMode.HYBRID
    max_questions: int = Field(default=3, ge=1, le=10)


class InterviewSessionArgs(Contract):
    session_id: uuid.UUID


class AnswerMockInterviewArgs(InterviewSessionArgs):
    answer: str = Field(min_length=1, max_length=10_000)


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
    # A preview is a generic immutable command envelope.  M5 only creates
    # artifacts; M6 registers the job-analysis commit command.
    arguments: dict[str, Any]
    status: Literal["pending", "executed", "expired", "rejected", "stale_preview"]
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


class MemoryContextView(Contract):
    id: uuid.UUID
    kind: str = Field(max_length=32)
    content: str = Field(max_length=500)


class TraceView(Contract):
    kind: Literal["model", "tool"]
    name: str = Field(max_length=120)
    status: Literal["complete", "failed", "cached"]
    active_seconds: float = 0.0
    input_chars: int = 0
    output_chars: int = 0
    tokens: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    usage_state: Literal["known", "unknown", "partial", "none"] = "none"
    error: str | None = None


class ObservabilityView(Contract):
    traces: list[TraceView] = Field(default_factory=list, max_length=100)
    model_attempts: int = 0
    tool_attempts: int = 0
    failures: int = 0
    cached_steps: int = 0
    active_seconds: float = 0.0
    model_active_seconds: float = 0.0
    tool_active_seconds: float = 0.0
    tokens: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    usage_state: Literal["known", "unknown", "partial", "none"] = "none"
    memory_count: int = 0


class TaskResultView(Contract):
    summary: str = ""
    error: str | None = None
    artifacts: list[Artifact] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    pending: list[PendingView] = Field(default_factory=list)
    memories: list[MemoryContextView] = Field(default_factory=list)
    observability: ObservabilityView | None = None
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
