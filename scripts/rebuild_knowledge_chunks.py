"""Rebuild uploaded knowledge documents with the current cleaner and chunking rules."""

from __future__ import annotations

import argparse
import asyncio
import uuid

from job_radar.core.config import Settings
from job_radar.db.session import create_session_factory
from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.llm.runtime import RuntimeModelGateway
from job_radar.llm.settings import ModelSettingsStore
from job_radar.rag.files import KnowledgeFileStore
from job_radar.rag.parsing import DocumentParser
from job_radar.rag.rewriting import SimpleQueryRewriter
from job_radar.rag.service import RagService


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", required=True, type=uuid.UUID)
    parser.add_argument("--apply", action="store_true", help="Replace chunks; otherwise only show scope.")
    parser.add_argument("--enable-ocr", action="store_true", help="Use OCR for PDF pages when rebuilding.")
    return parser.parse_args()


async def rebuild(args: argparse.Namespace) -> int:
    settings = Settings()
    session_factory = create_session_factory(settings.database_url)
    model_gateway = RuntimeModelGateway(
        ModelSettingsStore(settings.model_settings_path),
        timeout_seconds=settings.model_request_timeout_seconds,
    )
    service = RagService(
        lambda: SqlAlchemyUnitOfWork(session_factory),
        model_gateway,
        SimpleQueryRewriter(),
        settings,
    )
    parser = DocumentParser(max_pdf_pages=settings.knowledge_pdf_max_pages)
    file_store = KnowledgeFileStore(settings.knowledge_upload_directory)
    rebuilt = 0
    skipped = 0
    try:
        for document in await service.list_documents(args.user_id):
            stored_file = document.metadata.get("stored_file")
            file_name = document.metadata.get("file_name")
            if not isinstance(stored_file, str) or not isinstance(file_name, str):
                skipped += 1
                continue
            path = file_store.resolve(stored_file)
            if not path.is_file():
                print(f"missing: {document.id} {file_name}")
                skipped += 1
                continue
            parsed = await asyncio.to_thread(
                parser.parse,
                file_name,
                path.read_bytes(),
                enable_ocr=args.enable_ocr,
            )
            if not args.apply:
                print(f"would rebuild: {document.id} {file_name} ({document.chunk_count} chunks)")
                continue
            rebuilt_document = await service.rebuild_document_chunks(
                args.user_id, document.id, parsed.content
            )
            if rebuilt_document is None:
                raise RuntimeError(f"document disappeared while rebuilding: {document.id}")
            rebuilt += 1
            print(f"rebuilt: {rebuilt_document.id} {file_name} ({rebuilt_document.chunk_count} chunks)")
    finally:
        await model_gateway.close()
        await session_factory.dispose()
    print(f"rebuilt={rebuilt} skipped={skipped} applied={args.apply}")
    return rebuilt


def main() -> None:
    asyncio.run(rebuild(_parse_args()))


if __name__ == "__main__":
    main()
