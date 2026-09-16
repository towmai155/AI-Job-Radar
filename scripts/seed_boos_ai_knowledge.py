"""Ingest the vendored boos-ai interview QA seed into this project's RAG."""

from __future__ import annotations

import argparse
import asyncio
import uuid

from job_radar.core.config import Settings
from job_radar.db.session import create_session_factory
from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.llm.embedding import FakeEmbedding
from job_radar.rag.boos_ai_knowledge import ingest_boos_ai_knowledge
from job_radar.rag.rewriting import SimpleQueryRewriter
from job_radar.rag.service import RagService


async def seed(user_id: uuid.UUID) -> tuple[int, int]:
    settings = Settings()
    sessions = create_session_factory(settings.database_url)
    service = RagService(
        lambda: SqlAlchemyUnitOfWork(sessions),
        FakeEmbedding(settings.embedding_dimensions),
        SimpleQueryRewriter(),
        settings,
    )
    try:
        return await ingest_boos_ai_knowledge(service, user_id)
    finally:
        await sessions.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user-id", type=uuid.UUID, required=True)
    args = parser.parse_args()
    created, total = asyncio.run(seed(args.user_id))
    print(f"Seeded {created} boos-ai QA documents; total={total}")


if __name__ == "__main__":
    main()
