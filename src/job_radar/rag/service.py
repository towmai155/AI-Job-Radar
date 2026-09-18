"""Document ingestion and BM25 + pgvector + RRF hybrid retrieval."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable

from job_radar.core.config import Settings
from job_radar.db.uow import SqlAlchemyUnitOfWork
from job_radar.llm.budget import TaskBudgetContext
from job_radar.llm.embedding import EmbeddingPort
from job_radar.rag.chunking import chunk_document, text_hash
from job_radar.rag.domain import (
    DOCUMENT_TYPES,
    DenseHit,
    KnowledgeDocument,
    KnowledgeDocumentInput,
    RetrievalHit,
    RetrievalResult,
    StoredChunk,
)
from job_radar.rag.repository import RagRepository
from job_radar.rag.rewriting import QueryRewriter
from job_radar.rag.scoring import bm25_rank, reciprocal_rank_fusion

UnitOfWorkFactory = Callable[[], SqlAlchemyUnitOfWork]
logger = logging.getLogger(__name__)


class RagService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        embedding: EmbeddingPort,
        query_rewriter: QueryRewriter,
        settings: Settings,
    ) -> None:
        self._uow_factory = uow_factory
        self._embedding = embedding
        self._query_rewriter = query_rewriter
        self._settings = settings

    async def ingest(self, document: KnowledgeDocumentInput, *, budget: TaskBudgetContext | None = None) -> tuple[KnowledgeDocument, bool]:
        if document.document_type not in DOCUMENT_TYPES:
            raise ValueError(f"unsupported document type: {document.document_type}")
        chunks = chunk_document(
            document.content,
            max_chars=self._settings.rag_chunk_size,
            overlap=self._settings.rag_chunk_overlap,
        )
        if not chunks:
            raise ValueError("document content is empty after cleaning")
        embeddings = await self._embedding.embed_documents([chunk.content for chunk in chunks], budget=budget)
        self._validate_embeddings(embeddings)
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await RagRepository(uow.session).save_or_get_duplicate(
                document,
                content_hash=text_hash(document.content),
                chunks=chunks,
                embeddings=embeddings,
            )

    async def search(
        self,
        user_id: uuid.UUID,
        query: str,
        *,
        document_types: tuple[str, ...] = (),
        top_k: int = 5,
        budget: TaskBudgetContext | None = None,
    ) -> RetrievalResult:
        queries = await self._rewrite_or_original(query)
        rankings, chunks, dense_scores, sparse_scores = await self._retrieve(
            user_id, queries, document_types, budget
        )
        retried = self._is_low_confidence(rankings, dense_scores, sparse_scores)
        if retried:
            expanded = await self._expand_or_original(query)
            more_rankings, more_chunks, more_dense, more_sparse = await self._retrieve(
                user_id, expanded, document_types, budget
            )
            rankings.extend(more_rankings)
            chunks.update(more_chunks)
            _merge_max(dense_scores, more_dense)
            _merge_max(sparse_scores, more_sparse)
            queries = list(dict.fromkeys([*queries, *expanded]))

        fused = reciprocal_rank_fusion(rankings, k=self._settings.rag_rrf_k)
        hits = tuple(
            RetrievalHit(
                chunk_id=chunk_id,
                document_id=chunks[chunk_id].document_id,
                document_type=chunks[chunk_id].document_type,
                content=chunks[chunk_id].content,
                score=score,
                dense_similarity=dense_scores.get(chunk_id),
                bm25_score=sparse_scores.get(chunk_id),
                metadata=chunks[chunk_id].metadata,
            )
            for chunk_id, score in fused[:top_k]
        )
        return RetrievalResult(
            query=query,
            rewritten_queries=tuple(queries),
            retried=retried,
            hits=hits,
        )

    async def reindex(self, user_id: uuid.UUID, *, batch_size: int = 64, budget: TaskBudgetContext | None = None) -> int:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            inputs = await RagRepository(uow.session).embedding_inputs(user_id)
        if not inputs:
            return 0
        replacements: list[tuple[uuid.UUID, list[float]]] = []
        for offset in range(0, len(inputs), batch_size):
            batch = inputs[offset : offset + batch_size]
            vectors = await self._embedding.embed_documents([content for _, content in batch], budget=budget)
            self._validate_embeddings(vectors)
            replacements.extend(
                (chunk_id, vector) for (chunk_id, _), vector in zip(batch, vectors, strict=True)
            )
        async with self._uow_factory() as uow:
            assert uow.session is not None
            await RagRepository(uow.session).replace_embeddings(replacements)
        return len(replacements)

    async def list_documents(self, user_id: uuid.UUID) -> list[KnowledgeDocument]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await RagRepository(uow.session).list_documents(user_id)

    async def get_document(
        self, user_id: uuid.UUID, document_id: uuid.UUID
    ) -> KnowledgeDocument | None:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await RagRepository(uow.session).get_document(user_id, document_id)

    async def attach_original_file(
        self,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        *,
        source: str,
        metadata: dict[str, object],
    ) -> KnowledgeDocument | None:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await RagRepository(uow.session).attach_original_file(
                user_id, document_id, source=source, metadata=metadata
            )

    async def update_document(
        self,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        *,
        title: str | None = None,
        document_type: str | None = None,
        tags: list[str] | None = None,
    ) -> KnowledgeDocument | None:
        """Correct document-facing metadata and keep all chunks in sync."""
        if document_type is not None and document_type not in DOCUMENT_TYPES:
            raise ValueError(f"unsupported document type: {document_type}")
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await RagRepository(uow.session).update_document(
                user_id,
                document_id,
                title=title,
                document_type=document_type,
                tags=tags,
            )

    async def rebuild_document_chunks(
        self, user_id: uuid.UUID, document_id: uuid.UUID, content: str
    ) -> KnowledgeDocument | None:
        """Apply the current cleaner/chunker and regenerate embeddings for one document."""
        chunks = chunk_document(
            content,
            max_chars=self._settings.rag_chunk_size,
            overlap=self._settings.rag_chunk_overlap,
        )
        if not chunks:
            raise ValueError("document content is empty after cleaning")
        embeddings = await self._embedding.embed_documents([chunk.content for chunk in chunks])
        self._validate_embeddings(embeddings)
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await RagRepository(uow.session).replace_document_chunks(
                user_id,
                document_id,
                content_hash=text_hash(content),
                chunks=chunks,
                embeddings=embeddings,
            )

    async def _retrieve(
        self, user_id: uuid.UUID, queries: list[str], document_types: tuple[str, ...], budget: TaskBudgetContext | None
    ) -> tuple[
        list[list[uuid.UUID]],
        dict[uuid.UUID, StoredChunk],
        dict[uuid.UUID, float],
        dict[uuid.UUID, float],
    ]:
        embeddings = await asyncio.gather(*(self._embedding.embed_query(item, budget=budget) for item in queries))
        for vector in embeddings:
            self._validate_embeddings([vector])
        dense_tasks = [self._dense_search(user_id, vector, document_types) for vector in embeddings]
        sparse_task = self._list_chunks(user_id, document_types)
        *dense_results, corpus = await asyncio.gather(*dense_tasks, sparse_task)

        chunk_map = {chunk.id: chunk for chunk in corpus}
        rankings: list[list[uuid.UUID]] = []
        dense_scores: dict[uuid.UUID, float] = {}
        sparse_scores: dict[uuid.UUID, float] = {}
        for dense_hits in dense_results:
            rankings.append([hit.chunk.id for hit in dense_hits])
            for hit in dense_hits:
                chunk_map[hit.chunk.id] = hit.chunk
                dense_scores[hit.chunk.id] = max(
                    dense_scores.get(hit.chunk.id, -1.0), hit.similarity
                )
        documents = [(chunk.id, chunk.content) for chunk in corpus]
        for item in queries:
            sparse = bm25_rank(item, documents)[: self._settings.rag_candidate_limit]
            rankings.append([chunk_id for chunk_id, _ in sparse])
            for chunk_id, score in sparse:
                sparse_scores[chunk_id] = max(sparse_scores.get(chunk_id, 0.0), score)
        return rankings, chunk_map, dense_scores, sparse_scores

    async def _dense_search(
        self, user_id: uuid.UUID, vector: list[float], document_types: tuple[str, ...]
    ) -> list[DenseHit]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await RagRepository(uow.session).dense_search(
                user_id,
                vector,
                document_types=document_types,
                limit=self._settings.rag_candidate_limit,
            )

    async def _list_chunks(
        self, user_id: uuid.UUID, document_types: tuple[str, ...]
    ) -> list[StoredChunk]:
        async with self._uow_factory() as uow:
            assert uow.session is not None
            return await RagRepository(uow.session).list_chunks(user_id, document_types)

    async def _rewrite_or_original(self, query: str) -> list[str]:
        try:
            rewritten = await self._query_rewriter.rewrite(query)
        except Exception as exc:
            logger.warning("Query rewrite failed; using original query: %s", type(exc).__name__)
            return [query]
        return list(dict.fromkeys(item.strip() for item in rewritten if item.strip())) or [query]

    async def _expand_or_original(self, query: str) -> list[str]:
        try:
            expanded = await self._query_rewriter.expand(query)
        except Exception as exc:
            logger.warning("Query expansion failed; using original query: %s", type(exc).__name__)
            return [query]
        return list(dict.fromkeys(item.strip() for item in expanded if item.strip())) or [query]

    def _is_low_confidence(
        self,
        rankings: list[list[uuid.UUID]],
        dense_scores: dict[uuid.UUID, float],
        sparse_scores: dict[uuid.UUID, float],
    ) -> bool:
        if not any(rankings):
            return True
        best_dense = max(dense_scores.values(), default=-1.0)
        best_sparse = max(sparse_scores.values(), default=0.0)
        return best_dense < self._settings.rag_low_confidence_similarity and best_sparse < 1.0

    def _validate_embeddings(self, embeddings: list[list[float]]) -> None:
        expected = self._settings.embedding_dimensions
        if any(len(vector) != expected for vector in embeddings):
            raise ValueError(f"embedding dimension must be {expected}")


def _merge_max(target: dict[uuid.UUID, float], source: dict[uuid.UUID, float]) -> None:
    for item_id, value in source.items():
        target[item_id] = max(target.get(item_id, value), value)
