"""Deterministic Phase 3 retrieval tests."""

from __future__ import annotations

import uuid

import pytest

from job_radar.core.config import Settings
from job_radar.llm.embedding import FakeEmbedding
from job_radar.rag.chunking import chunk_document, chunk_text, clean_text, text_hash
from job_radar.rag.evaluation import mean_reciprocal_rank, ndcg_at_k, recall_at_k
from job_radar.rag.scoring import bm25_rank, reciprocal_rank_fusion, tokenize
from job_radar.rag.service import RagService


def test_chunking_hash_and_bm25_are_deterministic() -> None:
    text = "  Python  FastAPI  \r\n\r\n PostgreSQL pgvector "
    assert clean_text(text) == "Python FastAPI\nPostgreSQL pgvector"
    assert text_hash(text) == text_hash(clean_text(text))
    assert chunk_text("a" * 1_000, max_chars=300, overlap=50) == chunk_text(
        "a" * 1_000, max_chars=300, overlap=50
    )

    first, second = uuid.uuid4(), uuid.uuid4()
    ranking = bm25_rank(
        "FastAPI pgvector",
        [(first, "Python FastAPI pgvector"), (second, "React TypeScript")],
    )
    assert ranking[0][0] == first
    assert all(item_id != second for item_id, _ in ranking)


def test_structured_cleaning_and_heading_aware_chunk_metadata() -> None:
    text = """---
title: noisy export
tags: [rag]
---
# RAG

## Hybrid retrieval
BM25 and vector search are fused with RRF.

BM25 and vector search are fused with RRF.

[第 2 页]
## Evaluation
- Recall measures coverage.
- MRR measures the first relevant result.
"""

    chunks = chunk_document(text, max_chars=150, overlap=20)

    assert clean_text(text).startswith("# RAG")
    assert len(chunks) == 2
    assert chunks[0].section_title == "RAG › Hybrid retrieval"
    assert chunks[0].content.count("BM25 and vector search") == 1
    assert chunks[1].section_path == ("RAG", "Evaluation")
    assert chunks[1].page_number == 2
    assert "- Recall measures coverage." in chunks[1].content


def test_jieba_search_tokenization_keeps_domain_terms() -> None:
    tokens = tokenize("使用 FastAPI 和 pgvector 完成岗位匹配与混合检索")

    assert "fastapi" in tokens
    assert "pgvector" in tokens
    assert "岗位匹配" in tokens
    assert "混合检索" in tokens
    assert "岗" not in tokens


def test_rrf_deduplicates_each_ranking_and_has_stable_ties() -> None:
    first = uuid.UUID(int=1)
    second = uuid.UUID(int=2)
    fused = reciprocal_rank_fusion([[first, first, second], [second, first]], k=60)

    assert [item_id for item_id, _ in fused] == [first, second]
    assert fused[0][1] == fused[1][1]


def test_fixed_evaluation_metrics() -> None:
    first, second, third = uuid.UUID(int=1), uuid.UUID(int=2), uuid.UUID(int=3)
    rankings = [[first, second, third], [third, second, first]]
    relevant = [{first}, {second}]

    assert recall_at_k(rankings, relevant, k=2) == 1.0
    assert mean_reciprocal_rank(rankings, relevant) == 0.75
    assert ndcg_at_k(rankings, relevant, k=2) == pytest.approx((1 + 1 / 1.5849625) / 2)


class FailingRewriter:
    def __init__(self) -> None:
        self.rewrite_calls = 0
        self.expand_calls = 0

    async def rewrite(self, query: str) -> list[str]:
        self.rewrite_calls += 1
        raise RuntimeError("offline")

    async def expand(self, query: str) -> list[str]:
        self.expand_calls += 1
        raise RuntimeError("offline")


class EmptyRetrievalService(RagService):
    def __init__(self, rewriter: FailingRewriter) -> None:
        super().__init__(lambda: None, FakeEmbedding(), rewriter, Settings())  # type: ignore[arg-type]
        self.retrieval_calls = 0

    async def _retrieve(self, user_id, queries, document_types, budget):  # type: ignore[no-untyped-def]
        self.retrieval_calls += 1
        return [[]], {}, {}, {}


async def test_query_rewrite_fallback_and_only_one_second_retrieval() -> None:
    rewriter = FailingRewriter()
    service = EmptyRetrievalService(rewriter)

    result = await service.search(uuid.uuid4(), "RAG 实习")

    assert result.rewritten_queries == ("RAG 实习",)
    assert result.retried is True
    assert service.retrieval_calls == 2
    assert rewriter.rewrite_calls == 1
    assert rewriter.expand_calls == 1
