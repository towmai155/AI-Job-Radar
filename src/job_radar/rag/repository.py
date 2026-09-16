"""PostgreSQL/pgvector persistence adapter for RAG."""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from job_radar.db.models import KnowledgeChunkRecord, KnowledgeDocumentRecord, UserRecord
from job_radar.rag.chunking import TextChunk
from job_radar.rag.domain import (
    DenseHit,
    KnowledgeDocument,
    KnowledgeDocumentInput,
    StoredChunk,
)


def _to_chunk(record: KnowledgeChunkRecord) -> StoredChunk:
    return StoredChunk(
        id=record.id,
        document_id=record.document_id,
        user_id=record.user_id,
        document_type=record.document_type,
        position=record.position,
        content=record.content,
        metadata=record.attributes,
    )


class RagRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save_or_get_duplicate(
        self,
        document: KnowledgeDocumentInput,
        *,
        content_hash: str,
        chunks: list[TextChunk],
        embeddings: list[list[float]],
    ) -> tuple[KnowledgeDocument, bool]:
        await self._ensure_user(document.user_id)
        result = await self._session.execute(
            select(KnowledgeDocumentRecord).where(
                KnowledgeDocumentRecord.user_id == document.user_id,
                KnowledgeDocumentRecord.document_type == document.document_type,
                KnowledgeDocumentRecord.content_hash == content_hash,
            )
        )
        existing = result.scalar_one_or_none()
        if existing is not None:
            count = await self._chunk_count(existing.id)
            return self._to_document(existing, count), True

        record = KnowledgeDocumentRecord(
            user_id=document.user_id,
            document_type=document.document_type,
            title=document.title,
            source=document.source,
            content_hash=content_hash,
            attributes=document.metadata,
        )
        self._session.add(record)
        await self._session.flush()
        for position, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
            self._session.add(
                KnowledgeChunkRecord(
                    document_id=record.id,
                    user_id=document.user_id,
                    document_type=document.document_type,
                    position=position,
                    content=chunk.content,
                    content_hash=hashlib.sha256(chunk.content.encode("utf-8")).hexdigest(),
                    attributes=_chunk_attributes(document, chunk),
                    embedding=embedding,
                )
            )
        await self._session.flush()
        return self._to_document(record, len(chunks)), False

    async def update_document(
        self,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        *,
        title: str | None,
        document_type: str | None,
        tags: list[str] | None,
    ) -> KnowledgeDocument | None:
        result = await self._session.execute(
            select(KnowledgeDocumentRecord).where(
                KnowledgeDocumentRecord.id == document_id,
                KnowledgeDocumentRecord.user_id == user_id,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None
        if document_type is not None and document_type != record.document_type:
            duplicate = await self._session.execute(
                select(KnowledgeDocumentRecord.id).where(
                    KnowledgeDocumentRecord.user_id == user_id,
                    KnowledgeDocumentRecord.document_type == document_type,
                    KnowledgeDocumentRecord.content_hash == record.content_hash,
                    KnowledgeDocumentRecord.id != record.id,
                )
            )
            if duplicate.scalar_one_or_none() is not None:
                raise ValueError("a document with this type and content already exists")
        if title is not None:
            record.title = title
        if tags is not None:
            record.attributes = {**record.attributes, "tags": tags}
        if document_type is not None:
            record.document_type = document_type
        await self._session.flush()

        chunks = await self._session.execute(
            select(KnowledgeChunkRecord).where(KnowledgeChunkRecord.document_id == record.id)
        )
        for chunk in chunks.scalars():
            chunk.document_type = record.document_type
            structural = {
                key: value
                for key, value in chunk.attributes.items()
                if key in {"section_title", "section_path", "page_number"}
            }
            chunk.attributes = {
                **record.attributes,
                **structural,
                "document_type": record.document_type,
                "source": record.source,
            }
        await self._session.flush()
        return self._to_document(record, await self._chunk_count(record.id))

    async def replace_document_chunks(
        self,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        *,
        content_hash: str,
        chunks: list[TextChunk],
        embeddings: list[list[float]],
    ) -> KnowledgeDocument | None:
        """Atomically replace a document's chunks after a cleaning strategy upgrade."""
        result = await self._session.execute(
            select(KnowledgeDocumentRecord)
            .where(
                KnowledgeDocumentRecord.id == document_id,
                KnowledgeDocumentRecord.user_id == user_id,
            )
            .with_for_update()
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None
        await self._session.execute(
            delete(KnowledgeChunkRecord).where(KnowledgeChunkRecord.document_id == document_id)
        )
        record.content_hash = content_hash
        document = KnowledgeDocumentInput(
            user_id=record.user_id,
            document_type=record.document_type,
            title=record.title,
            source=record.source,
            content="",
            metadata=record.attributes,
        )
        for position, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
            self._session.add(
                KnowledgeChunkRecord(
                    document_id=record.id,
                    user_id=record.user_id,
                    document_type=record.document_type,
                    position=position,
                    content=chunk.content,
                    content_hash=hashlib.sha256(chunk.content.encode("utf-8")).hexdigest(),
                    attributes=_chunk_attributes(document, chunk),
                    embedding=embedding,
                )
            )
        await self._session.flush()
        return self._to_document(record, len(chunks))

    async def list_chunks(
        self, user_id: uuid.UUID, document_types: tuple[str, ...]
    ) -> list[StoredChunk]:
        statement = select(KnowledgeChunkRecord).where(KnowledgeChunkRecord.user_id == user_id)
        if document_types:
            statement = statement.where(KnowledgeChunkRecord.document_type.in_(document_types))
        result = await self._session.execute(
            statement.order_by(KnowledgeChunkRecord.document_id, KnowledgeChunkRecord.position)
        )
        return [_to_chunk(record) for record in result.scalars().all()]

    async def list_documents(self, user_id: uuid.UUID) -> list[KnowledgeDocument]:
        result = await self._session.execute(
            select(KnowledgeDocumentRecord, func.count(KnowledgeChunkRecord.id))
            .outerjoin(
                KnowledgeChunkRecord,
                KnowledgeChunkRecord.document_id == KnowledgeDocumentRecord.id,
            )
            .where(KnowledgeDocumentRecord.user_id == user_id)
            .group_by(KnowledgeDocumentRecord.id)
            .order_by(KnowledgeDocumentRecord.created_at.desc(), KnowledgeDocumentRecord.id)
        )
        return [self._to_document(record, int(count)) for record, count in result.all()]

    async def get_document(
        self, user_id: uuid.UUID, document_id: uuid.UUID
    ) -> KnowledgeDocument | None:
        result = await self._session.execute(
            select(KnowledgeDocumentRecord).where(
                KnowledgeDocumentRecord.id == document_id,
                KnowledgeDocumentRecord.user_id == user_id,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None
        return self._to_document(record, await self._chunk_count(record.id))

    async def list_document_chunks(
        self, user_id: uuid.UUID, document_id: uuid.UUID
    ) -> list[StoredChunk]:
        result = await self._session.execute(
            select(KnowledgeChunkRecord)
            .where(
                KnowledgeChunkRecord.user_id == user_id,
                KnowledgeChunkRecord.document_id == document_id,
            )
            .order_by(KnowledgeChunkRecord.position)
        )
        return [_to_chunk(record) for record in result.scalars().all()]

    async def attach_original_file(
        self,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        *,
        source: str,
        metadata: dict[str, object],
    ) -> KnowledgeDocument | None:
        result = await self._session.execute(
            select(KnowledgeDocumentRecord).where(
                KnowledgeDocumentRecord.id == document_id,
                KnowledgeDocumentRecord.user_id == user_id,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None
        record.source = source
        record.attributes = {**record.attributes, **metadata}
        await self._session.flush()
        return self._to_document(record, await self._chunk_count(record.id))

    async def dense_search(
        self,
        user_id: uuid.UUID,
        embedding: list[float],
        *,
        document_types: tuple[str, ...],
        limit: int,
    ) -> list[DenseHit]:
        distance = KnowledgeChunkRecord.embedding.cosine_distance(embedding).label("distance")
        statement = select(KnowledgeChunkRecord, distance).where(
            KnowledgeChunkRecord.user_id == user_id
        )
        if document_types:
            statement = statement.where(KnowledgeChunkRecord.document_type.in_(document_types))
        result = await self._session.execute(
            statement.order_by(distance, KnowledgeChunkRecord.id).limit(limit)
        )
        return [
            DenseHit(chunk=_to_chunk(record), similarity=max(-1.0, min(1.0, 1.0 - float(value))))
            for record, value in result.all()
        ]

    async def embedding_inputs(self, user_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
        result = await self._session.execute(
            select(KnowledgeChunkRecord.id, KnowledgeChunkRecord.content)
            .where(KnowledgeChunkRecord.user_id == user_id)
            .order_by(KnowledgeChunkRecord.id)
        )
        return [(chunk_id, content) for chunk_id, content in result.all()]

    async def replace_embeddings(self, embeddings: list[tuple[uuid.UUID, list[float]]]) -> None:
        for chunk_id, embedding in embeddings:
            await self._session.execute(
                update(KnowledgeChunkRecord)
                .where(KnowledgeChunkRecord.id == chunk_id)
                .values(embedding=embedding)
            )
        await self._session.flush()

    async def _ensure_user(self, user_id: uuid.UUID) -> None:
        if await self._session.get(UserRecord, user_id) is None:
            self._session.add(UserRecord(id=user_id))
            await self._session.flush()

    async def _chunk_count(self, document_id: uuid.UUID) -> int:
        result = await self._session.execute(
            select(func.count())
            .select_from(KnowledgeChunkRecord)
            .where(KnowledgeChunkRecord.document_id == document_id)
        )
        return int(result.scalar_one())

    @staticmethod
    def _to_document(record: KnowledgeDocumentRecord, chunk_count: int) -> KnowledgeDocument:
        return KnowledgeDocument(
            id=record.id,
            user_id=record.user_id,
            document_type=record.document_type,
            title=record.title,
            source=record.source,
            chunk_count=chunk_count,
            metadata=record.attributes,
            created_at=record.created_at.isoformat() if record.created_at else None,
        )


def _chunk_attributes(document: KnowledgeDocumentInput, chunk: TextChunk) -> dict[str, object]:
    return {
        **document.metadata,
        **chunk.metadata(),
        "document_type": document.document_type,
        "source": document.source,
    }
