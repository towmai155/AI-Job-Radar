"""Knowledge document ingestion HTTP endpoints."""

from __future__ import annotations

import asyncio
import uuid
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse

from apps.api.dependencies import get_document_parser, get_knowledge_file_store, get_rag_service
from apps.api.routers.rag_contracts import (
    DocumentIngestRequest,
    DocumentResponse,
    DocumentType,
    DocumentUpdateRequest,
    DocumentUploadResponse,
    ExternalSeedRequest,
    ExternalSeedResponse,
    KnowledgeDocumentListItem,
    KnowledgeRebuildRequest,
    KnowledgeRebuildResponse,
)
from job_radar.rag.boos_ai_knowledge import ingest_boos_ai_knowledge
from job_radar.rag.domain import KnowledgeDocument, KnowledgeDocumentInput
from job_radar.rag.files import KnowledgeFileStore, StoredKnowledgeFile
from job_radar.rag.parsing import DocumentParseError, DocumentParser
from job_radar.rag.service import RagService

router = APIRouter()


@router.post("/documents", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def ingest_document(
    request: DocumentIngestRequest,
    service: Annotated[RagService, Depends(get_rag_service)],
    file_store: Annotated[KnowledgeFileStore, Depends(get_knowledge_file_store)],
) -> DocumentResponse:
    data = request.content.encode("utf-8")
    file_name = f"{request.title}.txt"
    stored = await asyncio.to_thread(file_store.save, request.user_id, file_name, data)
    metadata = {
        **request.metadata,
        "file_name": file_name,
        "media_type": "text/plain",
        "page_count": 1,
        "ocr_pages": [],
        "ocr_image_count": 0,
        "extraction_method": "text",
        "stored_file": stored.relative_path,
        "file_size": len(data),
    }
    try:
        document, deduplicated = await service.ingest(
            KnowledgeDocumentInput(
                user_id=request.user_id,
                document_type=request.document_type,
                title=request.title,
                content=request.content,
                source=f"text:{stored.relative_path}",
                metadata=metadata,
            )
        )
        document = await _keep_or_attach_original(
            service, file_store, document, stored, metadata, f"text:{stored.relative_path}"
        )
    except Exception:
        await asyncio.to_thread(file_store.remove_if_created, stored)
        raise
    return DocumentResponse(
        id=document.id,
        user_id=document.user_id,
        document_type=document.document_type,
        title=document.title,
        source=document.source,
        chunk_count=document.chunk_count,
        deduplicated=deduplicated,
    )


@router.post(
    "/documents/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    request: Request,
    user_id: Annotated[uuid.UUID, Form()],
    document_type: Annotated[DocumentType, Form()],
    file: Annotated[UploadFile, File()],
    service: Annotated[RagService, Depends(get_rag_service)],
    parser: Annotated[DocumentParser, Depends(get_document_parser)],
    file_store: Annotated[KnowledgeFileStore, Depends(get_knowledge_file_store)],
    title: Annotated[str | None, Form()] = None,
    enable_ocr: Annotated[bool, Form()] = True,
) -> DocumentUploadResponse:
    max_bytes = request.app.state.settings.knowledge_upload_max_bytes
    data = await file.read(max_bytes + 1)
    await file.close()
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"文件超过 {max_bytes // 1024 // 1024} MB 限制。",
        )
    try:
        parsed = await asyncio.to_thread(
            parser.parse,
            file.filename or "knowledge.txt",
            data,
            enable_ocr=enable_ocr,
        )
    except DocumentParseError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    display_title = (title or "").strip() or parsed.file_name.rsplit(".", 1)[0]
    if len(display_title) > 240:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="文档标题不能超过 240 个字符。",
        )
    stored = await asyncio.to_thread(file_store.save, user_id, parsed.file_name, data)
    metadata: dict[str, object] = {
        "file_name": parsed.file_name,
        "media_type": parsed.media_type,
        "page_count": parsed.page_count,
        "ocr_pages": list(parsed.ocr_pages),
        "ocr_image_count": parsed.ocr_image_count,
        "extraction_method": parsed.extraction_method,
        "stored_file": stored.relative_path,
        "file_size": len(data),
    }
    try:
        document, deduplicated = await service.ingest(
            KnowledgeDocumentInput(
                user_id=user_id,
                document_type=document_type,
                title=display_title,
                content=parsed.content,
                source=f"upload:{stored.relative_path}",
                metadata=metadata,
            )
        )
        document = await _keep_or_attach_original(
            service, file_store, document, stored, metadata, f"upload:{stored.relative_path}"
        )
    except Exception:
        await asyncio.to_thread(file_store.remove_if_created, stored)
        raise
    return DocumentUploadResponse(
        id=document.id,
        user_id=document.user_id,
        document_type=document.document_type,
        title=document.title,
        source=document.source,
        chunk_count=document.chunk_count,
        deduplicated=deduplicated,
        file_name=str(document.metadata.get("file_name") or parsed.file_name),
        media_type=str(document.metadata.get("media_type") or parsed.media_type),
        page_count=int(document.metadata.get("page_count") or parsed.page_count),
        ocr_pages=list(document.metadata.get("ocr_pages") or parsed.ocr_pages),
        ocr_image_count=int(document.metadata.get("ocr_image_count") or parsed.ocr_image_count),
        extraction_method=str(
            document.metadata.get("extraction_method") or parsed.extraction_method
        ),
        stored_path=str(document.metadata.get("stored_file") or stored.relative_path),
    )


@router.get("/documents", response_model=list[KnowledgeDocumentListItem])
async def list_documents(
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[RagService, Depends(get_rag_service)],
    file_store: Annotated[KnowledgeFileStore, Depends(get_knowledge_file_store)],
) -> list[KnowledgeDocumentListItem]:
    documents = await service.list_documents(user_id)
    return [_document_list_item(document, file_store) for document in documents]


@router.post("/documents/rebuild", response_model=KnowledgeRebuildResponse)
async def rebuild_documents(
    request: KnowledgeRebuildRequest,
    service: Annotated[RagService, Depends(get_rag_service)],
    parser: Annotated[DocumentParser, Depends(get_document_parser)],
    file_store: Annotated[KnowledgeFileStore, Depends(get_knowledge_file_store)],
) -> KnowledgeRebuildResponse:
    """Recreate chunks and embeddings for documents that retain an original file."""
    rebuilt_documents = 0
    rebuilt_chunks = 0
    skipped_documents = 0
    failed_documents: list[str] = []
    for document in await service.list_documents(request.user_id):
        stored_file = document.metadata.get("stored_file")
        file_name = document.metadata.get("file_name")
        if not isinstance(stored_file, str) or not isinstance(file_name, str):
            skipped_documents += 1
            continue
        try:
            path = file_store.resolve(stored_file)
            if not path.is_file():
                skipped_documents += 1
                continue
            parsed = await asyncio.to_thread(
                parser.parse,
                file_name,
                await asyncio.to_thread(path.read_bytes),
                enable_ocr=bool(
                    document.metadata.get("ocr_pages")
                    or document.metadata.get("ocr_image_count")
                ),
            )
            rebuilt = await service.rebuild_document_chunks(
                request.user_id, document.id, parsed.content
            )
            if rebuilt is None:
                failed_documents.append(document.title)
                continue
            rebuilt_documents += 1
            rebuilt_chunks += rebuilt.chunk_count
        except (DocumentParseError, OSError, ValueError):
            failed_documents.append(document.title)
    return KnowledgeRebuildResponse(
        rebuilt_documents=rebuilt_documents,
        rebuilt_chunks=rebuilt_chunks,
        skipped_documents=skipped_documents,
        failed_documents=failed_documents,
    )


@router.patch("/documents/{document_id}", response_model=KnowledgeDocumentListItem)
async def update_document(
    document_id: uuid.UUID,
    request: DocumentUpdateRequest,
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[RagService, Depends(get_rag_service)],
    file_store: Annotated[KnowledgeFileStore, Depends(get_knowledge_file_store)],
) -> KnowledgeDocumentListItem:
    if request.title is None and request.document_type is None and request.tags is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="at least one document field must be supplied",
        )
    normalized_tags = (
        list(dict.fromkeys(tag.strip() for tag in request.tags if tag.strip()))
        if request.tags is not None
        else None
    )
    try:
        document = await service.update_document(
            user_id,
            document_id,
            title=request.title,
            document_type=request.document_type,
            tags=normalized_tags,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="knowledge document not found")
    return _document_list_item(document, file_store)


@router.get("/documents/{document_id}/file", response_class=FileResponse)
async def download_document_file(
    document_id: uuid.UUID,
    user_id: Annotated[uuid.UUID, Query()],
    service: Annotated[RagService, Depends(get_rag_service)],
    file_store: Annotated[KnowledgeFileStore, Depends(get_knowledge_file_store)],
) -> FileResponse:
    document = await service.get_document(user_id, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="知识文档不存在。")
    stored_path = str(document.metadata.get("stored_file") or "")
    if not stored_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="该知识记录由系统生成，没有可下载的原始文件。",
        )
    try:
        path = file_store.resolve(stored_path)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="原始文件路径无效。"
        ) from exc
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="数据库记录存在，但原始文件已经丢失。",
        )
    return FileResponse(
        path,
        media_type=str(document.metadata.get("media_type") or "application/octet-stream"),
        filename=str(document.metadata.get("file_name") or path.name),
    )


@router.post("/seeds/boos-ai", response_model=ExternalSeedResponse)
async def seed_boos_ai(
    request: ExternalSeedRequest,
    service: Annotated[RagService, Depends(get_rag_service)],
) -> ExternalSeedResponse:
    created, total = await ingest_boos_ai_knowledge(service, request.user_id)
    return ExternalSeedResponse(created=created, total=total)


async def _keep_or_attach_original(
    service: RagService,
    file_store: KnowledgeFileStore,
    document: KnowledgeDocument,
    stored: StoredKnowledgeFile,
    metadata: dict[str, object],
    source: str,
) -> KnowledgeDocument:
    existing_path = str(document.metadata.get("stored_file") or "")
    if existing_path:
        try:
            existing_file_available = file_store.resolve(existing_path).is_file()
        except ValueError:
            existing_file_available = False
        if existing_file_available:
            if existing_path != stored.relative_path:
                await asyncio.to_thread(file_store.remove_if_created, stored)
            return document
    attached = await service.attach_original_file(
        document.user_id,
        document.id,
        source=source,
        metadata=metadata,
    )
    return attached or document


def _document_list_item(
    document: KnowledgeDocument, file_store: KnowledgeFileStore
) -> KnowledgeDocumentListItem:
    metadata = document.metadata
    stored_path = str(metadata.get("stored_file") or "") or None
    has_original = False
    if stored_path:
        try:
            has_original = file_store.resolve(stored_path).is_file()
        except ValueError:
            has_original = False
    return KnowledgeDocumentListItem(
        id=document.id,
        user_id=document.user_id,
        document_type=document.document_type,
        title=document.title,
        source=document.source,
        chunk_count=document.chunk_count,
        created_at=document.created_at,
        has_original_file=has_original,
        file_name=str(metadata.get("file_name") or "") or None,
        media_type=str(metadata.get("media_type") or "") or None,
        file_size=int(metadata["file_size"]) if metadata.get("file_size") is not None else None,
        stored_path=stored_path,
        tags=[str(tag) for tag in metadata.get("tags", []) if str(tag).strip()]
        if isinstance(metadata.get("tags"), list)
        else [],
    )
