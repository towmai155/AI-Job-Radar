"""PostgreSQL-backed checks for the resumable interview-preparation Agent."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings


def _job_payload(user_id: uuid.UUID, title: str, company: str) -> dict[str, object]:
    return {
        "user_id": str(user_id),
        "company": company,
        "title": title,
        "source_kind": "demo",
        "raw_text": f"{title}：熟悉 Python、FastAPI 和 SQL，负责后端 API 开发。",
        "requirements": ["Python", "FastAPI", "SQL"],
        "responsibilities": ["开发后端 API"],
    }


def test_interview_prep_agent_waits_resumes_and_survives_an_app_restart(tmp_path: Path) -> None:
    user_id = uuid.uuid4()
    settings = Settings(model_settings_path=str(tmp_path / "model_settings.json"))
    with TestClient(create_app(settings)) as client:
        profile = client.post(
            "/api/v1/profiles",
            json={
                "user_id": str(user_id),
                "target_roles": ["Python 后端实习"],
                "target_cities": ["上海"],
                "skills": ["Python", "FastAPI"],
                "experience_keywords": ["接口开发"],
                "availability": "可实习 3 个月",
            },
        )
        first_job = client.post(
            "/api/v1/jobs/import", json=_job_payload(user_id, "Python 后端实习", "示例科技")
        )
        second_job = client.post(
            "/api/v1/jobs/import", json=_job_payload(user_id, "数据分析实习", "另一科技")
        )
        started = client.post(
            "/api/v1/rag/interview-prep/start",
            json={"user_id": str(user_id), "goal": "帮我准备面试"},
        )

    assert profile.status_code == first_job.status_code == second_job.status_code == 201
    assert started.status_code == 201
    waiting = started.json()
    assert waiting["status"] == "waiting_user"
    assert "请确认" in waiting["pending_question"]
    assert waiting["tools_used"] == ["list_jobs"]

    # A new application instance sees the waiting run, proving the state is not process-local.
    with TestClient(create_app(settings)) as client:
        restored = client.get(
            "/api/v1/rag/interview-prep/waiting",
            params={"user_id": str(user_id), "conversation_id": waiting["conversation_id"]},
        )
        reply_token = str(uuid.uuid4())
        resumed = client.post(
            f"/api/v1/rag/interview-prep/{waiting['agent_run_id']}/resume",
            json={
                "user_id": str(user_id),
                "answer": "我选择 Python 后端实习",
                "reply_token": reply_token,
            },
        )
        duplicate = client.post(
            f"/api/v1/rag/interview-prep/{waiting['agent_run_id']}/resume",
            json={
                "user_id": str(user_id),
                "answer": "重复提交不应再次执行",
                "reply_token": reply_token,
            },
        )
        messages = client.get(
            f"/api/v1/rag/conversations/{waiting['conversation_id']}/messages",
            params={"user_id": str(user_id)},
        )
        other_user = client.post(
            f"/api/v1/rag/interview-prep/{waiting['agent_run_id']}/resume",
            json={
                "user_id": str(uuid.uuid4()),
                "answer": "越权回复",
                "reply_token": str(uuid.uuid4()),
            },
        )

    assert restored.status_code == 200
    assert restored.json()["agent_run_id"] == waiting["agent_run_id"]
    assert resumed.status_code == 200
    complete = resumed.json()
    assert complete["status"] == "complete"
    assert complete["tools_used"] == [
        "list_jobs",
        "get_job_detail",
        "get_profile",
        "search_knowledge",
    ]
    assert "岗位重点" in complete["answer"]
    assert duplicate.status_code == 200
    assert duplicate.json()["message_id"] == complete["message_id"]
    assert [item["role"] for item in messages.json()] == ["user", "assistant", "user", "assistant"]
    assert other_user.status_code == 404
