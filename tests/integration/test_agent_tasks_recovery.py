"""Inject failures at the write/checkpoint boundary, using the real database."""

import uuid

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.agent_tasks.repository import TaskRepository
from tests.integration.test_agent_tasks_api import resume_payload, settings_for, start_draft


def test_committed_write_replays_without_duplicate_after_checkpoint_failure(tmp_path, monkeypatch):
    settings = settings_for(tmp_path)
    user = uuid.uuid4()
    original = TaskRepository.confirm
    failed = False

    async def fail_after_commit(self, *args):
        nonlocal failed
        result = await original(self, *args)
        if not failed:
            failed = True
            raise RuntimeError("simulated crash after commit")
        return result

    with TestClient(create_app(settings)) as client:
        task, _ = start_draft(client, user)
        payload = resume_payload(task, user)
        monkeypatch.setattr(TaskRepository, "confirm", fail_after_commit)
        response = client.post(f"/api/v1/agent-tasks/{task['id']}/resume", json=payload)
        assert response.status_code == 503
        assert len(client.get("/api/v1/applications", params={"user_id": str(user)}).json()) == 1

    monkeypatch.setattr(TaskRepository, "confirm", original)
    with TestClient(create_app(settings)) as client:
        response = client.post(f"/api/v1/agent-tasks/{task['id']}/resume", json=payload)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "complete"
        assert len(client.get("/api/v1/applications", params={"user_id": str(user)}).json()) == 1


def test_recovery_surfaces_interrupt_after_projection_failure(tmp_path, monkeypatch):
    settings = settings_for(tmp_path)
    user = uuid.uuid4()
    original = TaskRepository.save
    failed = False

    async def fail_projection(self, task_id, status, result):
        nonlocal failed
        if status == "waiting_user" and not failed:
            failed = True
            raise RuntimeError("projection unavailable")
        return await original(self, task_id, status, result)

    with TestClient(create_app(settings)) as client:
        monkeypatch.setattr(TaskRepository, "save", fail_projection)
        response = client.post("/api/v1/agent-tasks", json={"user_id": str(user), "request_id": str(uuid.uuid4()), "goal": "准备面试"})
        assert response.status_code == 503
        task = client.get("/api/v1/agent-tasks", params={"user_id": str(user)}).json()[0]
        assert task["status"] == "failed"
        response = client.post(f"/api/v1/agent-tasks/{task['id']}/resume", json={"user_id": str(user), "request_id": str(uuid.uuid4())})
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "waiting_user"
        assert response.json()["result"]["pending"][0]["kind"] == "question"
