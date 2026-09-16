"""Run the small fixed Phase 3 hybrid-retrieval evaluation."""

from __future__ import annotations

import asyncio
import json
import math
import uuid
from pathlib import Path

from job_radar.llm.embedding import FakeEmbedding
from job_radar.rag.evaluation import mean_reciprocal_rank, ndcg_at_k, recall_at_k
from job_radar.rag.scoring import bm25_rank, reciprocal_rank_fusion

DATASET = Path(__file__).with_name("dataset.json")


async def evaluate() -> dict[str, float]:
    payload = json.loads(DATASET.read_text(encoding="utf-8"))
    documents = [(uuid.UUID(item["id"]), item["content"]) for item in payload["documents"]]
    embedder = FakeEmbedding()
    document_vectors = await embedder.embed_documents([content for _, content in documents])
    rankings: list[list[uuid.UUID]] = []
    relevant: list[set[uuid.UUID]] = []
    for item in payload["queries"]:
        query_vector = await embedder.embed_query(item["query"])
        dense = sorted(
            (
                (document_id, _cosine(query_vector, vector))
                for (document_id, _), vector in zip(documents, document_vectors, strict=True)
            ),
            key=lambda pair: (-pair[1], str(pair[0])),
        )
        sparse = bm25_rank(item["query"], documents)
        fused = reciprocal_rank_fusion(
            [[document_id for document_id, _ in dense], [document_id for document_id, _ in sparse]]
        )
        rankings.append([document_id for document_id, _ in fused])
        relevant.append({uuid.UUID(value) for value in item["relevant_ids"]})
    return {
        "Recall@5": recall_at_k(rankings, relevant, k=5),
        "MRR": mean_reciprocal_rank(rankings, relevant),
        "nDCG@5": ndcg_at_k(rankings, relevant, k=5),
    }


def _cosine(left: list[float], right: list[float]) -> float:
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=True)) / (left_norm * right_norm)


if __name__ == "__main__":
    metrics = asyncio.run(evaluate())
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
