"""Job deep analysis generation and persistence integration tests."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings


def test_generate_and_refresh_job_deep_analysis() -> None:
    user_id = uuid.uuid4()
    app = create_app(Settings())

    with TestClient(app) as client:
        profile = client.post(
            "/api/v1/profiles",
            json={
                "user_id": str(user_id),
                "target_roles": ["Python 后端实习生"],
                "target_cities": ["深圳"],
                "skills": ["Python", "FastAPI", "PostgreSQL"],
                "experience_keywords": ["RAG", "混合检索"],
                "availability": "每周五天",
            },
        )
        assert profile.status_code == 201
        job = client.post(
            "/api/v1/jobs/import",
            json={
                "user_id": str(user_id),
                "company": "示例科技",
                "title": "Python 后端实习生",
                "city": "深圳",
                "source_kind": "demo",
                "raw_text": "负责 Python FastAPI 服务、PostgreSQL 数据库和 RAG 检索功能开发。",
                "requirements": ["Python", "FastAPI", "Docker"],
                "responsibilities": ["开发后端 API", "维护 RAG 检索链路"],
            },
        ).json()["job"]

        first = client.post(
            f"/api/v1/job-analyses/{job['id']}/generate",
            json={"user_id": str(user_id)},
        )
        second = client.post(
            f"/api/v1/job-analyses/{job['id']}/generate",
            json={"user_id": str(user_id)},
        )
        listed = client.get("/api/v1/job-analyses", params={"user_id": str(user_id)})

    assert first.status_code == 200
    assert "match_score" not in first.json()["content"]
    assert first.json()["content"]["self_introduction"]
    assert first.json()["content"]["resume_suggestions"]
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["version"] == 2
    assert [item["job_id"] for item in listed.json()] == [job["id"]]
