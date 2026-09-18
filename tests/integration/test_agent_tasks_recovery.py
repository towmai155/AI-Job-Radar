"""Inject failures at the write/checkpoint boundary, using the real database."""

import asyncio
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from apps.api.main import create_app
from job_radar.agent_tasks.checkpoints import ThreadedPostgresSaver
from job_radar.agent_tasks.repository import TaskRepository
from job_radar.agent_tasks.service import AgentTaskService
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


@pytest.mark.parametrize("first_operation", ["resume", "delete"])
def test_delete_and_resume_share_lock_before_checkpoint_cleanup(tmp_path, monkeypatch, first_operation):
    settings = settings_for(tmp_path)
    user = uuid.uuid4()
    entered = threading.Event()
    release = threading.Event()
    deleted_threads = []
    original_delete = ThreadedPostgresSaver.adelete_thread
    original_project = AgentTaskService.project

    async def paused_delete(self, thread_id):
        deleted_threads.append(thread_id)
        if first_operation == "delete":
            entered.set()
            assert await asyncio.to_thread(release.wait, 10)
        await original_delete(self, thread_id)

    async def paused_project(self, *args):
        if first_operation == "resume":
            entered.set()
            assert await asyncio.to_thread(release.wait, 10)
        return await original_project(self, *args)

    with TestClient(create_app(settings)) as client:
        task, _ = start_draft(client, user)
        # Reproduce a projection failure with an intact confirmation checkpoint.
        url = make_url(settings.database_url).set(drivername="postgresql").render_as_string(hide_password=False)
        with psycopg.connect(url) as conn:
            conn.execute("UPDATE agent_tasks SET status = 'failed' WHERE id = %s", (task["id"],))
        monkeypatch.setattr(ThreadedPostgresSaver, "adelete_thread", paused_delete)
        monkeypatch.setattr(AgentTaskService, "project", paused_project)
        route = f"/api/v1/agent-tasks/{task['id']}"
        payload = {"user_id": str(user), "request_id": str(uuid.uuid4())}

        def resume():
            return client.post(f"{route}/resume", json=payload)

        def delete():
            return client.delete(route, params={"user_id": str(user)})

        first, second = (resume, delete) if first_operation == "resume" else (delete, resume)
        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(first)
            try:
                assert entered.wait(10)
                rejected = pool.submit(second).result(timeout=10)
                assert rejected.status_code == 409, rejected.text
            finally:
                release.set()
            result = future.result(timeout=10)

        if first_operation == "resume":
            assert result.status_code == 200, result.text
            assert result.json()["result"]["pending"] == task["result"]["pending"]
            assert deleted_threads == []
            completed = client.post(f"{route}/resume", json=resume_payload(task, user))
            assert completed.status_code == 200, completed.text
            assert completed.json()["status"] == "complete"
        else:
            assert result.status_code == 204, result.text
            assert deleted_threads == [task["id"]]
            assert client.get(route, params={"user_id": str(user)}).status_code == 404


def test_checkpoint_cleanup_failure_releases_lock_and_preserves_task(tmp_path, monkeypatch):
    settings = settings_for(tmp_path)
    user = uuid.uuid4()

    async def fail_cleanup(self, thread_id):
        raise RuntimeError("checkpoint unavailable")

    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        task, _ = start_draft(client, user)
        route = f"/api/v1/agent-tasks/{task['id']}"
        assert client.post(f"{route}/resume", json=resume_payload(task, user)).status_code == 200
        with monkeypatch.context() as patch:
            patch.setattr(ThreadedPostgresSaver, "adelete_thread", fail_cleanup)
            assert client.delete(route, params={"user_id": str(user)}).status_code == 500
        assert client.get(route, params={"user_id": str(user)}).json()["status"] == "complete"
        assert client.delete(route, params={"user_id": str(user)}).status_code == 204
