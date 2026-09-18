"""Real PostgreSQL checkpoints, restart recovery and atomic write confirmation."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from apps.api.main import create_app
from job_radar.core.config import Settings


def settings_for(tmp_path: Path):
    return Settings(model_settings_path=str(tmp_path / "models.json"))


def start_draft(client, user):
    job = client.post("/api/v1/jobs/import", json={
        "user_id": str(user), "company": "测试公司", "title": "Python 后端",
        "source_kind": "demo", "raw_text": "Python 后端开发，熟悉 SQL、FastAPI 和关系型数据库，负责业务接口开发。",
        "requirements": ["Python"], "responsibilities": ["API 开发"],
    })
    assert job.status_code == 201, job.text
    request = {"user_id": str(user), "request_id": str(uuid.uuid4()), "goal": "生成 Python 后端投递草稿"}
    response = client.post("/api/v1/agent-tasks", json=request)
    assert response.status_code == 201, response.text
    return response.json(), request


def resume_payload(task, user, approved=True):
    pending = task["result"]["pending"][0]
    return {"user_id": str(user), "request_id": str(uuid.uuid4()), "interrupt_id": pending["id"],
            "preview_id": pending["preview"]["id"], "approved": approved}


def test_draft_confirmation_survives_restart_and_is_idempotent(tmp_path):
    settings = settings_for(tmp_path)
    user = uuid.uuid4()
    with TestClient(create_app(settings)) as client:
        task, request = start_draft(client, user)
        assert task["status"] == "waiting_user"
        assert task["result"]["budget"]["tool_calls"] == 4
        repeat = client.post("/api/v1/agent-tasks", json=request)
        assert repeat.json()["id"] == task["id"]
        assert client.get("/api/v1/applications", params={"user_id": str(user)}).json() == []
    with TestClient(create_app(settings)) as client:
        route = f"/api/v1/agent-tasks/{task['id']}"
        assert client.get(route, params={"user_id": str(uuid.uuid4())}).status_code == 404
        payload = resume_payload(task, user)
        result = client.post(f"{route}/resume", json=payload)
        assert result.status_code == 200, result.text
        assert result.json()["status"] == "complete"
        assert result.json()["previews"][0]["status"] == "executed"
        again = client.post(f"{route}/resume", json=payload)
        assert again.status_code == 200
        assert again.json()["previews"] == result.json()["previews"]
        changed = client.post(f"{route}/resume", json={**payload, "approved": False})
        assert changed.status_code == 409
        assert len(client.get("/api/v1/applications", params={"user_id": str(user)}).json()) == 1


def test_terminal_task_can_be_deleted_but_waiting_task_cannot(tmp_path):
    settings = settings_for(tmp_path)
    user = uuid.uuid4()
    with TestClient(create_app(settings)) as client:
        task, _ = start_draft(client, user)
        route = f"/api/v1/agent-tasks/{task['id']}"
        assert client.delete(route, params={"user_id": str(user)}).status_code == 409

        completed = client.post(
            f"{route}/resume",
            json=resume_payload(task, user),
        )
        assert completed.status_code == 200, completed.text
        assert completed.json()["status"] == "complete"

        deleted = client.delete(route, params={"user_id": str(user)})
        assert deleted.status_code == 204, deleted.text
        assert client.get(route, params={"user_id": str(user)}).status_code == 404
        assert client.get("/api/v1/agent-tasks", params={"user_id": str(user)}).json() == []
        # Deleting a task does not roll back an already-confirmed business write.
        assert len(client.get("/api/v1/applications", params={"user_id": str(user)}).json()) == 1


def test_rejected_and_expired_previews_never_write(tmp_path):
    settings = settings_for(tmp_path)
    with TestClient(create_app(settings)) as client:
        for expired in (False, True):
            user = uuid.uuid4()
            task, _ = start_draft(client, user)
            if expired:
                url = make_url(settings.database_url).set(drivername="postgresql").render_as_string(hide_password=False)
                with psycopg.connect(url) as conn:
                    conn.execute("UPDATE agent_action_previews SET expires_at = now() - interval '1 second' WHERE task_id = %s", (task["id"],))
            result = client.post(f"/api/v1/agent-tasks/{task['id']}/resume", json=resume_payload(task, user, expired))
            assert result.status_code == 200, result.text
            assert result.json()["previews"][0]["status"] == ("expired" if expired else "rejected")
            assert client.get("/api/v1/applications", params={"user_id": str(user)}).json() == []


def test_resume_rejects_wrong_preview_and_cross_user(tmp_path):
    with TestClient(create_app(settings_for(tmp_path))) as client:
        user = uuid.uuid4()
        task, _ = start_draft(client, user)
        route = f"/api/v1/agent-tasks/{task['id']}/resume"
        payload = resume_payload(task, user)
        assert client.post(route, json={**payload, "preview_id": str(uuid.uuid4())}).status_code == 409
        assert client.post(route, json={**payload, "user_id": str(uuid.uuid4())}).status_code == 404
        assert client.post(route, json={**payload, "arguments": {"content": "changed"}}).status_code == 422


def test_concurrent_confirmation_creates_only_one_draft(tmp_path):
    with TestClient(create_app(settings_for(tmp_path))) as client:
        user = uuid.uuid4()
        task, _ = start_draft(client, user)
        route = f"/api/v1/agent-tasks/{task['id']}/resume"
        payload = resume_payload(task, user)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: client.post(route, json=payload), range(2)))
        assert all(r.status_code in (200, 409) for r in results), [r.text for r in results]
        assert any(r.status_code == 200 for r in results)
        assert len(client.get("/api/v1/applications", params={"user_id": str(user)}).json()) == 1


def test_multi_agent_question_and_restart(tmp_path):
    settings = settings_for(tmp_path)
    user = uuid.uuid4()
    with TestClient(create_app(settings)) as client:
        response = client.post("/api/v1/agent-tasks", json={"user_id": str(user), "request_id": str(uuid.uuid4()), "goal": "准备面试"})
        assert response.status_code == 201, response.text
        task = response.json()
        assert task["status"] == "waiting_user"
    with TestClient(create_app(settings)) as client:
        response = client.post(f"/api/v1/agent-tasks/{task['id']}/resume", json={
            "user_id": str(user), "request_id": str(uuid.uuid4()),
            "interrupt_id": task["result"]["pending"][0]["id"], "answer": "暂时没有目标职位"})
        assert response.status_code == 200, response.text
        task = response.json()
        assert task["result"]["artifacts"][0]["agent"] == "interview_prep"
        assert task["result"]["pending"][0]["kind"] == "question"


def test_agent_can_run_a_resumable_hybrid_mock_interview(tmp_path):
    settings = settings_for(tmp_path)
    user = uuid.uuid4()
    with TestClient(create_app(settings)) as client:
        job = client.post("/api/v1/jobs/import", json={
            "user_id": str(user), "company": "面试测试公司", "title": "Python Agent 实习",
            "source_kind": "demo",
            "raw_text": "负责 Python、FastAPI、RAG 和 Agent 工具调用开发。",
            "requirements": ["Python", "FastAPI"],
            "responsibilities": ["开发 Agent 平台和工具调用流程"],
        })
        assert job.status_code == 201, job.text
        task = client.post("/api/v1/agent-tasks", json={
            "user_id": str(user), "request_id": str(uuid.uuid4()),
            "goal": "请开始针对 Python Agent 实习的 hybrid 模拟面试，逐题问我",
        }).json()
        assert task["status"] == "waiting_user"
        assert task["result"]["pending"][0]["kind"] == "question"
        assert {step["tool"] for step in task["steps"]} >= {"list_jobs", "start_mock_interview"}

        answer = (
            "我负责设计 FastAPI 异步接口和 Agent 工具调用，使用 PostgreSQL 保存任务状态，"
            "通过混合检索和集成测试验证结果，并记录了延迟和召回率指标。"
            "我会先定义超时边界和错误分类，再对可重试错误做有限退避重试；"
            "如果依赖持续失败，就返回缓存或降级结果，并保留 trace 和告警，避免阻塞整个 Agent 流程。"
        )
        for _ in range(3):
            pending = task["result"]["pending"][0]
            task = client.post(
                f"/api/v1/agent-tasks/{task['id']}/resume",
                json={
                    "user_id": str(user), "request_id": str(uuid.uuid4()),
                    "interrupt_id": pending["id"], "answer": answer,
                },
            ).json()
            if task["status"] == "complete":
                break

        assert task["status"] == "complete"
        tool_names = {step["tool"] for step in task["steps"]}
        assert "answer_mock_interview" in tool_names
        assert "模拟面试评分" in task["result"]["artifacts"][0]["summary"]


def test_agent_task_automatically_exposes_relevant_long_term_memory(tmp_path):
    settings = settings_for(tmp_path)
    user = uuid.uuid4()
    with TestClient(create_app(settings)) as client:
        memory = client.post("/api/v1/rag/memories", json={
            "user_id": str(user),
            "kind": "preference",
            "content": "理想城市是上海，优先考虑上海及周边岗位。",
        })
        assert memory.status_code == 201, memory.text

        response = client.post("/api/v1/agent-tasks", json={
            "user_id": str(user), "request_id": str(uuid.uuid4()),
            "goal": "筛选适合我的 AI Agent 岗位",
        })
        assert response.status_code == 201, response.text
        task = response.json()

        assert task["result"]["memories"] == [{
            "id": memory.json()["id"],
            "kind": "preference",
            "content": "理想城市是上海，优先考虑上海及周边岗位。",
        }]
        observability = task["result"]["observability"]
        assert observability["model_attempts"] >= 1
        assert observability["memory_count"] == 1
        assert observability["traces"]
