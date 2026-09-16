"""PostgreSQL-backed Phase 1 API integration tests."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings


def test_profile_and_job_import_remain_user_scoped_and_deduplicated() -> None:
    user_id = uuid.uuid4()
    app = create_app(Settings())
    profile_payload = {
        "user_id": str(user_id),
        "target_roles": ["AI 应用开发实习生"],
        "target_cities": ["上海"],
        "skills": ["Python", "FastAPI", "RAG"],
        "experience_keywords": ["检索优化"],
        "availability": "可实习 3 个月",
    }
    job_payload = {
        "user_id": str(user_id),
        "company": "示例科技",
        "title": "AI 应用开发实习生",
        "city": "上海",
        "source_kind": "demo",
        "raw_text": "负责 RAG 检索优化、FastAPI 服务开发，并参与岗位分析能力建设。",
        "requirements": ["python", "fastapi", "rag", "docker"],
        "responsibilities": ["负责检索优化"],
    }

    with TestClient(app) as client:
        profile_response = client.post("/api/v1/profiles", json=profile_payload)
        first_import = client.post("/api/v1/jobs/import", json=job_payload)
        duplicate_import = client.post("/api/v1/jobs/import", json=job_payload)

        assert profile_response.status_code == 201
        assert first_import.status_code == 201
        assert first_import.json()["deduplicated"] is False
        assert duplicate_import.status_code == 201
        assert duplicate_import.json()["deduplicated"] is True

        job_id = first_import.json()["job"]["id"]
        list_response = client.get(f"/api/v1/jobs?user_id={user_id}&city=上海")
        detail_response = client.get(f"/api/v1/jobs/{job_id}?user_id={user_id}")

        assert list_response.status_code == 200
        assert len(list_response.json()) == 1
        assert detail_response.status_code == 200
        assert detail_response.json()["raw_text"] == job_payload["raw_text"]
        assert detail_response.json()["requirements"] == job_payload["requirements"]

        delete_response = client.delete(f"/api/v1/jobs/{job_id}?user_id={user_id}")
        assert delete_response.status_code == 204
        assert client.get(f"/api/v1/jobs/{job_id}?user_id={user_id}").status_code == 404


def test_removed_job_match_endpoint_is_not_exposed() -> None:
    app = create_app(Settings())

    paths = {route.path for route in app.routes if hasattr(route, "path")}

    assert "/api/v1/jobs/{job_id}/match" not in paths
