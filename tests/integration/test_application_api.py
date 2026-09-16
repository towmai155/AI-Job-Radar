"""Application idempotency and review-state integration tests."""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings


def test_prepare_is_idempotent_and_approval_cannot_be_repeated() -> None:
    user_id = uuid.uuid4()
    app = create_app(Settings())
    job_payload = {
        "user_id": str(user_id),
        "company": "示例公司",
        "title": "Python 后端实习生",
        "source_kind": "demo",
        "raw_text": "负责 Python FastAPI 后端接口开发和自动化测试工作。",
    }
    key = f"application-{uuid.uuid4()}"

    with TestClient(app) as client:
        job_id = client.post("/api/v1/jobs/import", json=job_payload).json()["job"]["id"]
        payload = {
            "user_id": str(user_id),
            "job_id": job_id,
            "draft": {"summary": "申请 Python 后端实习岗位"},
        }
        first = client.post(
            "/api/v1/applications/prepare", json=payload, headers={"Idempotency-Key": key}
        )
        duplicate = client.post(
            "/api/v1/applications/prepare", json=payload, headers={"Idempotency-Key": key}
        )

        assert first.status_code == 201
        assert first.json()["status"] == "DRAFT"
        assert duplicate.json()["id"] == first.json()["id"]
        assert duplicate.json()["deduplicated"] is True

        listed = client.get("/api/v1/applications", params={"user_id": str(user_id)})
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()] == [first.json()["id"]]
        assert listed.json()[0]["draft"] == payload["draft"]

        application_id = first.json()["id"]
        approved = client.post(
            f"/api/v1/applications/{application_id}/approve", json={"user_id": str(user_id)}
        )
        repeated = client.post(
            f"/api/v1/applications/{application_id}/approve", json={"user_id": str(user_id)}
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "APPROVED"
        assert repeated.status_code == 409
        assert repeated.json()["detail"] == "该投递草稿已经处理，不能重复批准。"
