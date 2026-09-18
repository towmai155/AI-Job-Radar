"""PostgreSQL/RAG-backed Phase 4 interview API integration tests."""

from __future__ import annotations

import asyncio
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings
from job_radar.interviews.repository import InterviewRepository
from job_radar.llm.runtime import ModelProviderError


def _prepare_context(client: TestClient, user_id: uuid.UUID) -> str:
    client.post(
        "/api/v1/profiles",
        json={
            "user_id": str(user_id),
            "target_roles": ["AI 应用开发实习生"],
            "target_cities": ["上海"],
            "skills": ["Python", "FastAPI", "RAG", "PostgreSQL"],
            "experience_keywords": ["混合检索", "Agent"],
        },
    )
    job = client.post(
        "/api/v1/jobs/import",
        json={
            "user_id": str(user_id),
            "company": "示例科技",
            "title": "AI 应用开发实习生",
            "city": "上海",
            "source_kind": "demo",
            "raw_text": "负责 Python FastAPI 服务、RAG 混合检索、Agent 工具调用和 PostgreSQL 数据库开发。",
            "requirements": ["Python", "FastAPI", "RAG", "PostgreSQL"],
        },
    )
    client.post(
        "/api/v1/rag/documents",
        json={
            "user_id": str(user_id),
            "document_type": "project",
            "title": "AI Job Radar",
            "content": "项目使用 FastAPI、PostgreSQL、pgvector、BM25 和 RRF 实现混合检索，并使用 Fake 保证测试可重复。",
        },
    )
    return job.json()["job"]["id"]


def test_complete_interview_builds_four_dimension_report_and_writes_rag_review() -> None:
    user_id = uuid.uuid4()
    app = create_app(Settings())

    with TestClient(app) as client:
        job_id = _prepare_context(client, user_id)
        seeded = client.post("/api/v1/interviews/questions/seed")
        started = client.post(
            "/api/v1/interviews",
            json={"user_id": str(user_id), "job_id": job_id, "max_questions": 1},
        )
        indexed_job = client.post(
            "/api/v1/rag/search",
            json={
                "user_id": str(user_id),
                "query": "FastAPI RAG PostgreSQL 岗位要求",
                "document_types": ["job"],
            },
        )
        session_id = started.json()["id"]
        answered = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            json={
                "user_id": str(user_id),
                "answer": "我在项目中负责使用 FastAPI 设计异步接口，接入 PostgreSQL 和 pgvector，并用固定评测集验证 BM25 与 RRF。最终接口和检索测试全部通过，也记录了 Recall@5 和 MRR。",
            },
        )
        report = client.get(f"/api/v1/interviews/{session_id}/report?user_id={user_id}")
        review_search = client.post(
            "/api/v1/rag/search",
            json={
                "user_id": str(user_id),
                "query": "模拟面试复盘",
                "document_types": ["interview_review"],
            },
        )

    assert seeded.status_code == 200
    assert seeded.json()["total"] == 30
    assert started.status_code == 201
    assert started.json()["status"] == "ACTIVE"
    assert started.json()["mode"] == "hybrid"
    assert started.json()["job_id"] == job_id
    assert "示例科技" in started.json()["current_prompt"]
    assert "FastAPI" in started.json()["current_prompt"]
    assert "结合你应聘" in started.json()["current_prompt"]
    assert indexed_job.status_code == 200
    assert indexed_job.json()["hits"]
    assert indexed_job.json()["hits"][0]["metadata"]["job_id"] == job_id

    assert answered.status_code == 200
    body = answered.json()
    assert body["session"]["status"] == "COMPLETED"
    assert body["scored_turn"]["scores"]["technical"] >= 0
    assert body["scored_turn"]["total_score"] <= 100
    assert body["report"]["dimension_scores"].keys() == {
        "technical",
        "communication",
        "evidence",
        "job_fit",
    }
    assert report.status_code == 200
    assert report.json()["total_score"] == body["report"]["total_score"]
    assert review_search.status_code == 200
    assert review_search.json()["hits"]


def test_follow_up_depth_is_capped_at_two_and_session_can_resume() -> None:
    user_id = uuid.uuid4()
    app = create_app(Settings())

    with TestClient(app) as client:
        started = client.post(
            "/api/v1/interviews",
            json={"user_id": str(user_id), "target_role": "Python 实习生", "max_questions": 1},
        )
        session_id = started.json()["id"]
        first = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            json={"user_id": str(user_id), "answer": "我使用过 Python。"},
        )
        resumed = client.get(f"/api/v1/interviews/{session_id}?user_id={user_id}")
        second = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            json={"user_id": str(user_id), "answer": "主要负责接口。"},
        )
        third = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            json={"user_id": str(user_id), "answer": "结果通过了测试。"},
        )

    assert first.status_code == 200
    assert first.json()["session"]["turns"][-1]["depth"] == 1
    assert resumed.status_code == 200
    assert resumed.json()["current_prompt"] == first.json()["next_prompt"]
    assert second.status_code == 200
    assert second.json()["session"]["turns"][-1]["depth"] == 2
    assert third.status_code == 200
    assert third.json()["session"]["status"] == "COMPLETED"
    assert len(third.json()["session"]["turns"]) == 3


def test_active_interview_can_be_completed_explicitly_and_report_is_idempotent() -> None:
    user_id = uuid.uuid4()
    app = create_app(Settings())

    with TestClient(app) as client:
        started = client.post(
            "/api/v1/interviews",
            json={"user_id": str(user_id), "target_role": "后端实习生", "max_questions": 3},
        )
        session_id = started.json()["id"]
        answered = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            json={
                "user_id": str(user_id),
                "answer": "我负责后端接口的设计与实现，使用异步数据库访问并编写集成测试。遇到慢查询后通过执行计划定位索引问题，优化后延迟下降了 30%，最终相关测试全部通过。",
            },
        )
        completed = client.post(
            f"/api/v1/interviews/{session_id}/complete",
            json={"user_id": str(user_id)},
        )
        repeated = client.post(
            f"/api/v1/interviews/{session_id}/complete",
            json={"user_id": str(user_id)},
        )

    assert answered.status_code == 200
    assert answered.json()["session"]["status"] == "ACTIVE"
    assert completed.status_code == 200
    assert repeated.status_code == 200
    assert repeated.json() == completed.json()


def test_off_topic_answer_is_capped_instead_of_receiving_baseline_score() -> None:
    user_id = uuid.uuid4()
    app = create_app(Settings())

    with TestClient(app) as client:
        started = client.post(
            "/api/v1/interviews",
            json={"user_id": str(user_id), "target_role": "Python 实习生", "max_questions": 1},
        )
        answered = client.post(
            f"/api/v1/interviews/{started.json()['id']}/answers",
            json={"user_id": str(user_id), "answer": "今天天气不错，我准备去公园散步。"},
        )

    assert answered.status_code == 200
    assert answered.json()["scored_turn"]["total_score"] <= 10


@pytest.mark.parametrize("second_request", ["same", "different_id", "different_content"])
@pytest.mark.parametrize("final_answer", [False, True])
def test_concurrent_answers_score_once_and_replay_or_reject(monkeypatch, second_request, final_answer):
    user_id = uuid.uuid4()
    scoring_started = threading.Event()
    contender_waiting = threading.Event()
    evaluation_calls = 0
    lock_calls = 0
    original_lock = InterviewRepository.lock_answer

    async def observe_lock(self, session_id, request_id):
        nonlocal lock_calls
        lock_calls += 1
        if lock_calls == 2:
            contender_waiting.set()
        await original_lock(self, session_id, request_id)

    monkeypatch.setattr(InterviewRepository, "lock_answer", observe_lock)
    app = create_app(Settings())
    with TestClient(app) as client:
        job_id = _prepare_context(client, user_id)
        started = client.post("/api/v1/interviews", json={
            "user_id": str(user_id), "job_id": job_id, "mode": "curated", "max_questions": 1 if final_answer else 3,
        })
        assert started.status_code == 201, started.text
        session_id = started.json()["id"]
        original_generate = app.state.model_gateway.generate_json

        async def pause_scoring(system_prompt, payload, *, budget=None):
            nonlocal evaluation_calls
            if payload.get("operation") == "evaluate_answer":
                evaluation_calls += 1
                scoring_started.set()
                assert await asyncio.to_thread(contender_waiting.wait, 10)
            return await original_generate(system_prompt, payload, budget=budget)

        monkeypatch.setattr(app.state.model_gateway, "generate_json", pause_scoring)
        route = f"/api/v1/interviews/{session_id}/answers"
        payload = {"user_id": str(user_id), "request_id": str(uuid.uuid4()), "answer": "我使用过 Python。"}
        if final_answer:
            payload["answer"] = "我在项目中负责使用 FastAPI 设计异步接口，接入 PostgreSQL 和 pgvector，并用固定评测集验证 BM25 与 RRF。最终接口和检索测试全部通过，也记录了 Recall@5 和 MRR。"
        competing = dict(payload)
        if second_request == "different_id":
            competing["request_id"] = str(uuid.uuid4())
        elif second_request == "different_content":
            competing["answer"] = "我使用过 PostgreSQL。"

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(client.post, route, json=payload)
            assert scoring_started.wait(10)
            second = pool.submit(client.post, route, json=competing)
            first_response, second_response = first.result(timeout=20), second.result(timeout=20)

        assert first_response.status_code == 200, first_response.text
        assert second_response.status_code == (200 if second_request == "same" else 409), second_response.text
        if second_request == "same":
            assert second_response.json() == first_response.json()
        assert evaluation_calls == 1
        session = client.get(f"/api/v1/interviews/{session_id}", params={"user_id": str(user_id)}).json()
        assert len(session["turns"]) == (1 if final_answer else 2)
        assert session["status"] == ("COMPLETED" if final_answer else "ACTIVE")
        assert (first_response.json()["report"] is not None) is final_answer
        assert len([turn for turn in session["turns"] if turn["answer"] is not None]) == 1
        # A subsequent retry still replays the answer after both lock holders exit.
        replay = client.post(route, json=payload)
        assert replay.status_code == 200, replay.text
        assert replay.json() == first_response.json()
        assert evaluation_calls == 1


def test_failed_scoring_releases_answer_lock_and_allows_retry(monkeypatch):
    app = create_app(Settings())
    user_id = uuid.uuid4()
    attempts = 0
    with TestClient(app) as client:
        job_id = _prepare_context(client, user_id)
        started = client.post("/api/v1/interviews", json={
            "user_id": str(user_id), "job_id": job_id, "mode": "curated", "max_questions": 3,
        })
        assert started.status_code == 201, started.text
        original_generate = app.state.model_gateway.generate_json

        async def fail_once(system_prompt, payload, *, budget=None):
            nonlocal attempts
            if payload.get("operation") == "evaluate_answer":
                attempts += 1
                if attempts == 1:
                    raise ModelProviderError("provider unavailable")
            return await original_generate(system_prompt, payload, budget=budget)

        monkeypatch.setattr(app.state.model_gateway, "generate_json", fail_once)
        route = f"/api/v1/interviews/{started.json()['id']}/answers"
        payload = {"user_id": str(user_id), "request_id": str(uuid.uuid4()), "answer": "我使用过 Python。"}
        assert client.post(route, json=payload).status_code == 502
        with ThreadPoolExecutor(max_workers=1) as pool:
            response = pool.submit(client.post, route, json=payload).result(timeout=10)
        assert response.status_code == 200, response.text
        assert len(response.json()["session"]["turns"]) == 2
        assert client.post(route, json=payload).json() == response.json()
        assert attempts == 2
