"""PostgreSQL-backed browser capture API tests."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings


def test_capture_is_scored_deduplicated_and_user_managed() -> None:
    user_id = uuid.uuid4()
    app = create_app(Settings())
    profile = {
        "user_id": str(user_id),
        "target_roles": ["AI Agent 开发实习生"],
        "target_cities": ["上海"],
        "skills": ["Python", "FastAPI", "RAG"],
        "experience_keywords": ["LangGraph", "RAG"],
        "availability": "可实习 3 个月",
    }
    capture = {
        "user_id": str(user_id),
        "source_site": "boss",
        "company": "豹亮科技",
        "job_title": "AI Agent 开发实习生",
        "salary": "200-300元/天",
        "location": "上海",
        "job_url": "https://www.zhipin.com/job_detail/example.html",
        "captured_page_url": "https://www.zhipin.com/web/geek/jobs",
        "job_description": "使用 Python、FastAPI、LangGraph 和 RAG 参与 Agent 平台开发。",
        "job_tags": ["Python", "FastAPI", "RAG", "Docker"],
        "hr_name": "招聘者",
        "hr_status": "今日活跃",
        "job_unique_key": "example",
    }

    with TestClient(app) as client:
        assert client.post("/api/v1/profiles", json=profile).status_code == 201
        first = client.post("/api/v1/job-captures/capture", json=capture)
        duplicate = client.post("/api/v1/job-captures/capture", json=capture)

        assert first.status_code == 201
        assert first.json()["deduplicated"] is False
        assert duplicate.status_code == 201
        assert duplicate.json()["deduplicated"] is True
        captured = first.json()["capture"]
        assert captured["match_score"] >= 70
        assert captured["hr_active_score"] == 95
        assert captured["job_id"] is not None

        listed = client.get(f"/api/v1/job-captures?user_id={user_id}&minimum_score=70")
        assert listed.status_code == 200
        assert len(listed.json()) == 1

        status_response = client.post(
            f"/api/v1/job-captures/{captured['id']}/status",
            json={"user_id": str(user_id), "status": "contacted"},
        )
        assert status_response.status_code == 200
        assert status_response.json()["status"] == "contacted"

        deleted = client.delete(
            f"/api/v1/job-captures/{captured['id']}", params={"user_id": str(user_id)}
        )
        assert deleted.status_code == 204
        assert client.get(f"/api/v1/job-captures?user_id={user_id}").json() == []
        assert client.get(f"/api/v1/jobs?user_id={user_id}").json() == []
