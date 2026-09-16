"""Non-persistent, evidence-bound resume optimization integration tests."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings


def test_resume_optimization_is_grounded_and_not_persisted(tmp_path: Path) -> None:
    user_id = uuid.uuid4()
    app = create_app(
        Settings(
            model_settings_path=str(tmp_path / "missing-model-settings.json"),
            knowledge_upload_directory=str(tmp_path / "knowledge_uploads"),
        )
    )

    with TestClient(app) as client:
        resume = client.post(
            "/api/v1/rag/documents",
            json={
                "user_id": str(user_id),
                "document_type": "resume",
                "title": "后端开发简历",
                "content": "负责 FastAPI 服务开发，使用 PostgreSQL 和 pgvector 实现混合检索。",
                "metadata": {},
            },
        )
        job = client.post(
            "/api/v1/jobs/import",
            json={
                "user_id": str(user_id),
                "company": "示例科技",
                "title": "Python 后端工程师",
                "city": "上海",
                "source_kind": "demo",
                "raw_text": "负责 Python 后端 API 与 RAG 检索系统开发，要求熟悉 FastAPI 和 PostgreSQL。",
                "requirements": ["FastAPI", "PostgreSQL", "RAG"],
                "responsibilities": ["开发后端 API", "维护检索系统"],
            },
        )
        before = client.get("/api/v1/rag/documents", params={"user_id": str(user_id)})
        generated = client.post(
            "/api/v1/resume-optimization/generate",
            json={
                "user_id": str(user_id),
                "resume_document_id": resume.json()["id"],
                "job_id": job.json()["job"]["id"],
            },
        )
        after = client.get("/api/v1/rag/documents", params={"user_id": str(user_id)})

    assert resume.status_code == 201
    assert job.status_code == 201
    assert generated.status_code == 200
    result = generated.json()
    assert result["persisted"] is False
    assert result["resume_document_id"] == resume.json()["id"]
    assert result["job_id"] == job.json()["job"]["id"]
    assert result["content"]["suggestions"]
    assert result["content"]["suggestions"][0]["needs_confirmation"] is True
    assert result["content"]["suggestions"][0]["original"] in (
        "负责 FastAPI 服务开发，使用 PostgreSQL 和 pgvector 实现混合检索。"
    )
    assert len(after.json()) == len(before.json()) == 1


def test_resume_optimization_rejects_non_resume_document(tmp_path: Path) -> None:
    user_id = uuid.uuid4()
    app = create_app(
        Settings(
            model_settings_path=str(tmp_path / "missing-model-settings.json"),
            knowledge_upload_directory=str(tmp_path / "knowledge_uploads"),
        )
    )

    with TestClient(app) as client:
        document = client.post(
            "/api/v1/rag/documents",
            json={
                "user_id": str(user_id),
                "document_type": "project",
                "title": "项目说明",
                "content": "这是一个用于验证文档类型边界的后端项目说明。",
                "metadata": {},
            },
        ).json()
        job = client.post(
            "/api/v1/jobs/import",
            json={
                "user_id": str(user_id),
                "company": "示例科技",
                "title": "后端工程师",
                "source_kind": "demo",
                "raw_text": "负责后端服务开发和系统维护，要求掌握 Python 与数据库设计。",
                "requirements": ["Python"],
                "responsibilities": ["后端开发"],
            },
        ).json()["job"]
        response = client.post(
            "/api/v1/resume-optimization/generate",
            json={
                "user_id": str(user_id),
                "resume_document_id": document["id"],
                "job_id": job["id"],
            },
        )

    assert response.status_code == 404


def test_resume_optimization_rejects_resume_type_without_resume_in_file_name(
    tmp_path: Path,
) -> None:
    user_id = uuid.uuid4()
    app = create_app(
        Settings(
            model_settings_path=str(tmp_path / "missing-model-settings.json"),
            knowledge_upload_directory=str(tmp_path / "knowledge_uploads"),
        )
    )

    with TestClient(app) as client:
        document = client.post(
            "/api/v1/rag/documents",
            json={
                "user_id": str(user_id),
                "document_type": "resume",
                "title": "Python 后端面试题",
                "content": "这是一份 Python 后端面试题资料，不是用于投递的个人简历。",
                "metadata": {},
            },
        ).json()
        job = client.post(
            "/api/v1/jobs/import",
            json={
                "user_id": str(user_id),
                "company": "示例科技",
                "title": "后端工程师",
                "source_kind": "demo",
                "raw_text": "负责后端服务开发和系统维护，要求掌握 Python 与数据库设计。",
                "requirements": ["Python"],
                "responsibilities": ["后端开发"],
            },
        ).json()["job"]
        response = client.post(
            "/api/v1/resume-optimization/generate",
            json={
                "user_id": str(user_id),
                "resume_document_id": document["id"],
                "job_id": job["id"],
            },
        )

    assert response.status_code == 404
