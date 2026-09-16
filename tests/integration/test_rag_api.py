"""PostgreSQL/pgvector-backed Phase 3 API integration test."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings


def test_boos_ai_seed_is_imported_once_and_searchable() -> None:
    user_id = uuid.uuid4()
    app = create_app(Settings())
    with TestClient(app) as client:
        first = client.post("/api/v1/rag/seeds/boos-ai", json={"user_id": str(user_id)})
        duplicate = client.post("/api/v1/rag/seeds/boos-ai", json={"user_id": str(user_id)})
        search = client.post(
            "/api/v1/rag/search",
            json={
                "user_id": str(user_id),
                "query": "RAG 混合检索 BM25 和向量如何融合",
                "document_types": ["interview_question"],
                "top_k": 5,
            },
        )

    assert first.status_code == 200
    assert first.json() == {"created": 17, "total": 17}
    assert duplicate.json() == {"created": 0, "total": 17}
    assert search.status_code == 200
    assert any("混合检索" in hit["content"] for hit in search.json()["hits"])
    assert all(hit["metadata"]["license"] == "MIT" for hit in search.json()["hits"])


def test_rag_ingestion_deduplication_hybrid_search_and_user_isolation() -> None:
    user_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    app = create_app(Settings())
    payload = {
        "user_id": str(user_id),
        "document_type": "project",
        "title": "AI Job Radar 项目",
        "content": "使用 Python、FastAPI 和 PostgreSQL pgvector 开发 RAG。检索采用 BM25 与向量召回，再用 RRF 融合。",
        "metadata": {"skills": ["Python", "FastAPI", "RAG"]},
    }

    with TestClient(app) as client:
        first = client.post("/api/v1/rag/documents", json=payload)
        duplicate = client.post("/api/v1/rag/documents", json=payload)
        search = client.post(
            "/api/v1/rag/search",
            json={
                "user_id": str(user_id),
                "query": "BM25 RRF 混合检索项目",
                "document_types": ["project"],
                "top_k": 5,
            },
        )
        isolated = client.post(
            "/api/v1/rag/search",
            json={"user_id": str(other_user_id), "query": "BM25 RRF"},
        )

    assert first.status_code == 201
    assert first.json()["deduplicated"] is False
    assert first.json()["chunk_count"] >= 1
    assert duplicate.status_code == 201
    assert duplicate.json()["deduplicated"] is True
    assert duplicate.json()["id"] == first.json()["id"]

    assert search.status_code == 200
    result = search.json()
    assert result["hits"]
    assert result["hits"][0]["document_id"] == first.json()["id"]
    assert result["hits"][0]["bm25_score"] > 0
    assert result["evidence_chunk_ids"] == [item["chunk_id"] for item in result["hits"]]

    assert isolated.status_code == 200
    assert isolated.json()["hits"] == []


def test_text_file_upload_enters_selected_knowledge_domain(tmp_path: Path) -> None:
    user_id = uuid.uuid4()
    upload_directory = tmp_path / "knowledge_uploads"
    app = create_app(Settings(knowledge_upload_directory=str(upload_directory)))

    with TestClient(app) as client:
        uploaded = client.post(
            "/api/v1/rag/documents/upload",
            data={
                "user_id": str(user_id),
                "document_type": "technical_knowledge",
                "title": "FastAPI 技术栈",
                "enable_ocr": "true",
            },
            files={
                "file": (
                    "fastapi.md",
                    "# FastAPI\n依赖注入、异步路由与 Pydantic 校验。".encode(),
                    "text/markdown",
                )
            },
        )
        searched = client.post(
            "/api/v1/rag/search",
            json={
                "user_id": str(user_id),
                "query": "FastAPI 依赖注入 Pydantic",
                "document_types": ["technical_knowledge"],
                "top_k": 5,
            },
        )

    assert uploaded.status_code == 201
    assert uploaded.json()["media_type"] == "text/markdown"
    assert uploaded.json()["extraction_method"] == "text"
    assert uploaded.json()["chunk_count"] == 1
    assert (upload_directory / uploaded.json()["stored_path"]).read_bytes().startswith(b"# FastAPI")
    assert searched.status_code == 200
    assert searched.json()["hits"][0]["document_type"] == "technical_knowledge"


def test_pasted_text_is_persisted_and_documents_can_be_listed_and_downloaded(
    tmp_path: Path,
) -> None:
    user_id = uuid.uuid4()
    upload_directory = tmp_path / "knowledge_uploads"
    app = create_app(
        Settings(
            model_settings_path=str(tmp_path / "missing-model-settings.json"),
            knowledge_upload_directory=str(upload_directory),
        )
    )

    with TestClient(app) as client:
        created = client.post(
            "/api/v1/rag/documents",
            json={
                "user_id": str(user_id),
                "document_type": "project",
                "title": "Retrieval notes",
                "content": "Hybrid retrieval combines vector search, BM25 and RRF ranking.",
                "metadata": {},
            },
        )
        listed = client.get("/api/v1/rag/documents", params={"user_id": str(user_id)})
        downloaded = client.get(
            f"/api/v1/rag/documents/{created.json()['id']}/file",
            params={"user_id": str(user_id)},
        )

    assert created.status_code == 201
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    item = listed.json()[0]
    assert item["title"] == "Retrieval notes"
    assert item["has_original_file"] is True
    assert item["file_name"] == "Retrieval notes.txt"
    assert item["stored_path"]
    assert downloaded.status_code == 200
    assert downloaded.content.decode("utf-8").startswith("Hybrid retrieval")


def test_uploaded_documents_can_rebuild_chunks_from_their_original_file(tmp_path: Path) -> None:
    user_id = uuid.uuid4()
    app = create_app(
        Settings(
            model_settings_path=str(tmp_path / "missing-model-settings.json"),
            knowledge_upload_directory=str(tmp_path / "knowledge_uploads"),
        )
    )
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/rag/documents",
            json={
                "user_id": str(user_id),
                "document_type": "technical_knowledge",
                "title": "RAG operations",
                "content": "# Retrieval\nBM25 and vector search form a hybrid retrieval pipeline.",
                "metadata": {},
            },
        )
        rebuilt = client.post("/api/v1/rag/documents/rebuild", json={"user_id": str(user_id)})
        searched = client.post(
            "/api/v1/rag/search",
            json={
                "user_id": str(user_id),
                "query": "hybrid retrieval BM25",
                "document_types": ["technical_knowledge"],
            },
        )

    assert created.status_code == 201
    assert rebuilt.status_code == 200
    assert rebuilt.json() == {
        "rebuilt_documents": 1,
        "rebuilt_chunks": 1,
        "skipped_documents": 0,
        "failed_documents": [],
    }
    assert searched.status_code == 200
    assert searched.json()["hits"][0]["metadata"]["section_title"] == "Retrieval"


def test_document_type_title_and_tags_can_be_corrected_without_stale_chunks(tmp_path: Path) -> None:
    user_id = uuid.uuid4()
    app = create_app(
        Settings(
            model_settings_path=str(tmp_path / "missing-model-settings.json"),
            knowledge_upload_directory=str(tmp_path / "knowledge_uploads"),
        )
    )
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/rag/documents",
            json={
                "user_id": str(user_id),
                "document_type": "resume",
                "title": "Python interview notes",
                "content": "# FastAPI\nDependency injection validates request inputs.",
                "metadata": {},
            },
        )
        corrected = client.patch(
            f"/api/v1/rag/documents/{created.json()['id']}",
            params={"user_id": str(user_id)},
            json={
                "title": "FastAPI interview notes",
                "document_type": "technical_knowledge",
                "tags": ["FastAPI", "backend", "FastAPI"],
            },
        )
        old_type = client.post(
            "/api/v1/rag/search",
            json={
                "user_id": str(user_id),
                "query": "Dependency injection",
                "document_types": ["resume"],
            },
        )
        new_type = client.post(
            "/api/v1/rag/search",
            json={
                "user_id": str(user_id),
                "query": "Dependency injection",
                "document_types": ["technical_knowledge"],
            },
        )

    assert created.status_code == 201
    assert corrected.status_code == 200
    assert corrected.json()["title"] == "FastAPI interview notes"
    assert corrected.json()["document_type"] == "technical_knowledge"
    assert corrected.json()["tags"] == ["FastAPI", "backend"]
    assert old_type.json()["hits"] == []
    assert new_type.json()["hits"][0]["metadata"]["document_type"] == "technical_knowledge"
    assert new_type.json()["hits"][0]["metadata"]["section_title"] == "FastAPI"


def test_knowledge_answer_returns_grounded_citations(tmp_path: Path) -> None:
    user_id = uuid.uuid4()
    app = create_app(
        Settings(
            model_settings_path=str(tmp_path / "missing-model-settings.json"),
            knowledge_upload_directory=str(tmp_path / "knowledge_uploads"),
        )
    )
    with TestClient(app) as client:
        ingested = client.post(
            "/api/v1/rag/documents",
            json={
                "user_id": str(user_id),
                "document_type": "interview_question",
                "title": "MySQL 索引面试题",
                "content": "InnoDB 普通索引主要使用 B+Tree。全文索引使用倒排索引，空间索引可以使用 R-Tree。",
                "metadata": {"topic": "MySQL"},
            },
        )
        answered = client.post(
            "/api/v1/rag/answer",
            json={
                "user_id": str(user_id),
                "question": "MySQL 索引基于什么实现？",
                "document_types": ["interview_question"],
            },
        )

    assert ingested.status_code == 201
    assert answered.status_code == 200
    body = answered.json()
    assert "B+Tree" in body["answer"]
    assert body["insufficient_evidence"] is False
    assert len(body["citations"]) >= 1
    assert body["citations"][0]["document_id"] == ingested.json()["id"]


def test_knowledge_answer_streams_safe_execution_trace_and_answer_text(tmp_path: Path) -> None:
    user_id = uuid.uuid4()
    app = create_app(
        Settings(
            model_settings_path=str(tmp_path / "missing-model-settings.json"),
            knowledge_upload_directory=str(tmp_path / "knowledge_uploads"),
        )
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/rag/documents",
            json={
                "user_id": str(user_id),
                "document_type": "technical_knowledge",
                "title": "Hybrid retrieval",
                "content": "BM25 and vector search are fused with reciprocal rank fusion.",
                "metadata": {},
            },
        )
        with client.stream(
            "POST",
            "/api/v1/rag/answer/stream",
            json={"user_id": str(user_id), "question": "How does hybrid retrieval work?"},
        ) as response:
            payload = "".join(response.iter_text())

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: retrieval_started" not in payload
    assert '"stage": "retrieval_started"' in payload
    assert "event: answer_delta" in payload
    assert "event: complete" in payload


def test_knowledge_answer_explains_when_no_evidence_exists(tmp_path: Path) -> None:
    app = create_app(Settings(model_settings_path=str(tmp_path / "missing.json")))
    with TestClient(app) as client:
        answered = client.post(
            "/api/v1/rag/answer",
            json={
                "user_id": str(uuid.uuid4()),
                "question": "知识库里没有的问题",
            },
        )

    assert answered.status_code == 200
    assert answered.json()["insufficient_evidence"] is True
    assert answered.json()["citations"] == []


def test_knowledge_answer_can_run_non_persistent_resume_optimization_tool(tmp_path: Path) -> None:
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
                "title": "张三简历",
                "content": "使用 FastAPI 开发后端服务，并使用 PostgreSQL 设计数据模型。",
                "metadata": {},
            },
        )
        job = client.post(
            "/api/v1/jobs/import",
            json={
                "user_id": str(user_id),
                "company": "示例科技",
                "title": "Python 后端工程师",
                "source_kind": "demo",
                "raw_text": "负责 Python 后端 API 开发，要求熟悉 FastAPI 和 PostgreSQL。",
                "requirements": ["FastAPI", "PostgreSQL"],
                "responsibilities": ["开发后端 API"],
            },
        )
        before = client.get("/api/v1/rag/documents", params={"user_id": str(user_id)})
        answered = client.post(
            "/api/v1/rag/answer",
            json={"user_id": str(user_id), "question": "请帮我优化简历。"},
        )
        after = client.get("/api/v1/rag/documents", params={"user_id": str(user_id)})

    assert resume.status_code == 201
    assert job.status_code == 201
    assert answered.status_code == 200
    assert answered.json()["tools_used"] == ["optimize_resume_for_job"]
    assert "未保存" in answered.json()["answer"]
    assert len(before.json()) == len(after.json()) == 1


def test_conversation_and_long_term_memory_are_persisted_and_user_scoped(tmp_path: Path) -> None:
    user_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    app = create_app(
        Settings(
            model_settings_path=str(tmp_path / "missing-memory-model.json"),
            context_recent_messages=2,
            context_compression_trigger=4,
            context_max_chars=500,
        )
    )

    with TestClient(app) as client:
        first = client.post(
            "/api/v1/rag/answer",
            json={"user_id": str(user_id), "question": "我的目标岗位是 Python 后端实习生。"},
        )
        conversation_id = first.json()["conversation_id"]
        memories = client.get("/api/v1/rag/memories", params={"user_id": str(user_id)})
        recalled = client.post(
            "/api/v1/rag/answer",
            json={
                "user_id": str(user_id),
                "conversation_id": conversation_id,
                "question": "你记得我的目标岗位吗？",
            },
        )
        compressed = client.post(
            "/api/v1/rag/answer",
            json={
                "user_id": str(user_id),
                "conversation_id": conversation_id,
                "question": "继续说说刚才的目标。",
            },
        )
        messages = client.get(
            f"/api/v1/rag/conversations/{conversation_id}/messages",
            params={"user_id": str(user_id)},
        )
        isolated = client.get("/api/v1/rag/memories", params={"user_id": str(other_user_id)})
        conversation_list = client.get(
            "/api/v1/rag/conversations", params={"user_id": str(user_id)}
        )
        deleted = client.delete(
            f"/api/v1/rag/memories/{memories.json()[0]['id']}",
            params={"user_id": str(user_id)},
        )
        manual = client.post(
            "/api/v1/rag/memories",
            json={"user_id": str(user_id), "kind": "preference", "content": "偏好上海岗位"},
        )
        conversation_deleted = client.delete(
            f"/api/v1/rag/conversations/{conversation_id}", params={"user_id": str(user_id)}
        )

    assert first.status_code == 200
    assert first.json()["created_memories"][0]["kind"] == "goal"
    assert memories.status_code == 200
    assert memories.json()[0]["content"] == "Python 后端实习生"
    assert recalled.status_code == 200
    assert recalled.json()["insufficient_evidence"] is False
    assert recalled.json()["memory_ids"] == [memories.json()[0]["id"]]
    assert "Python 后端实习生" in recalled.json()["answer"]
    assert compressed.status_code == 200
    assert compressed.json()["context"]["compressed"] is True
    assert compressed.json()["context"]["summarized_messages"] == 2
    assert compressed.json()["context"]["included_messages"] == 2
    assert [item["role"] for item in messages.json()] == [
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert conversation_list.json()[0]["summarized_message_count"] == 2
    assert conversation_list.json()[0]["summary"]
    assert isolated.json() == []
    assert deleted.status_code == 204
    assert manual.status_code == 201
    assert manual.json()["content"] == "偏好上海岗位"
    assert conversation_deleted.status_code == 204
