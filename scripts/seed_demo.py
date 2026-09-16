"""Seed one repeatable end-to-end demo through the public FastAPI surface."""

from __future__ import annotations

import argparse
import uuid

import httpx

DEMO_USER_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--user-id", type=uuid.UUID, default=DEMO_USER_ID)
    args = parser.parse_args()
    user_id = str(args.user_id)
    with httpx.Client(base_url=args.api_url, timeout=30) as client:
        _check(
            client.post(
                "/api/v1/profiles",
                json={
                    "user_id": user_id,
                    "target_roles": ["AI application intern", "Python backend intern"],
                    "target_cities": ["Shanghai", "Hangzhou"],
                    "skills": ["Python", "FastAPI", "PostgreSQL", "RAG", "Docker"],
                    "experience_keywords": ["hybrid retrieval", "agent orchestration", "testing"],
                    "availability": "Available for a four-month internship",
                },
            )
        )
        _check(
            client.post(
                "/api/v1/jobs/import",
                json={
                    "user_id": user_id,
                    "company": "Galaxy Technology",
                    "title": "Python AI Application Intern",
                    "city": "Shanghai",
                    "source_kind": "demo",
                    "source_url": "https://example.test/jobs/python-intern",
                    "raw_text": (
                        "Build FastAPI services, hybrid RAG retrieval, and agent tools using "
                        "PostgreSQL, pgvector, and Docker. Python engineering and testing "
                        "experience are required."
                    ),
                    "requirements": ["Python", "FastAPI", "RAG", "PostgreSQL", "Docker"],
                    "responsibilities": [
                        "Build RAG services",
                        "Maintain agent tools",
                        "Write tests",
                    ],
                },
            )
        )
        for document in (
            {
                "document_type": "resume",
                "title": "Demo candidate resume",
                "content": (
                    "Experienced with Python, FastAPI, PostgreSQL, and Docker. Built AI Job "
                    "Radar with job analysis, knowledge-base Q&A, hybrid RAG, and mock interviews."
                ),
            },
            {
                "document_type": "project",
                "title": "AI Job Radar project",
                "content": (
                    "The project uses FastAPI and PostgreSQL with pgvector. Retrieval combines "
                    "jieba BM25, vector recall, and reciprocal-rank fusion."
                ),
            },
        ):
            _check(
                client.post(
                    "/api/v1/rag/documents",
                    json={"user_id": user_id, **document, "source": "local-demo"},
                )
            )
        _check(client.post("/api/v1/interviews/questions/seed"))
    print(f"Demo ready: user_id={user_id}")


def _check(response: httpx.Response) -> dict[str, object]:
    response.raise_for_status()
    return response.json()


if __name__ == "__main__":
    main()
