"""Local task endpoints; all execution and persistence stay in services."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from apps.api.dependencies import get_agent_task_service
from job_radar.agent_tasks.contracts import ResumeTask, StartTask, TaskListView, TaskView
from job_radar.agent_tasks.service import AgentTaskService

router = APIRouter(prefix="/agent-tasks", tags=["agent-tasks"])
Service = Annotated[AgentTaskService, Depends(get_agent_task_service)]


@router.post("", status_code=201, response_model=TaskView)
async def start(request: StartTask, service: Service) -> dict:
    return await service.start(request)


@router.get("", response_model=list[TaskListView])
async def list_tasks(user_id: uuid.UUID, service: Service,
                     limit: Annotated[int, Query(ge=1, le=100)] = 30,
                     offset: Annotated[int, Query(ge=0)] = 0) -> list[dict]:
    return await service.repo.list(user_id, limit, offset)


@router.get("/{task_id}", response_model=TaskView)
async def get_task(task_id: uuid.UUID, user_id: uuid.UUID, service: Service) -> dict:
    return await service.repo.get(user_id, task_id)


@router.delete("/{task_id}", status_code=204)
async def delete_task(task_id: uuid.UUID, user_id: uuid.UUID, service: Service) -> None:
    await service.delete(user_id, task_id)


@router.post("/{task_id}/resume", response_model=TaskView)
async def resume(task_id: uuid.UUID, request: ResumeTask, service: Service) -> dict:
    return await service.resume(task_id, request)
