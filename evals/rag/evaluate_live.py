"""Evaluate the running API against a human-labelled live retrieval dataset."""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

import httpx

from job_radar.rag.evaluation import mean_reciprocal_rank, ndcg_at_k, recall_at_k


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate live PostgreSQL/vector retrieval.")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--api-base-url", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--timeout", type=float, default=120.0)
    return parser.parse_args()


def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    dataset = _load_dataset(args.dataset)
    user_id = uuid.UUID(dataset["user_id"])
    k = int(dataset.get("k", 5))
    cases = dataset["queries"]
    rankings: list[list[uuid.UUID]] = []
    relevant: list[set[uuid.UUID]] = []
    details: list[dict[str, Any]] = []

    with httpx.Client(base_url=args.api_base_url.rstrip("/") + "/", timeout=args.timeout) as client:
        for case in cases:
            response = client.post(
                "rag/search",
                json={
                    "user_id": str(user_id),
                    "query": case["query"],
                    "document_types": case.get("document_types", []),
                    "top_k": k,
                },
            )
            response.raise_for_status()
            payload = response.json()
            ranking = [uuid.UUID(hit["chunk_id"]) for hit in payload["hits"]]
            expected = {uuid.UUID(item) for item in case["relevant_chunk_ids"]}
            rankings.append(ranking)
            relevant.append(expected)
            details.append(
                {
                    "id": case["id"],
                    "query": case["query"],
                    "rewritten_queries": payload["rewritten_queries"],
                    "retried": payload["retried"],
                    f"recall@{k}": recall_at_k([ranking], [expected], k=k),
                    "reciprocal_rank": mean_reciprocal_rank([ranking], [expected]),
                    f"ndcg@{k}": ndcg_at_k([ranking], [expected], k=k),
                    "expected_chunk_ids": [str(item) for item in expected],
                    "returned": [
                        {
                            "rank": rank,
                            "chunk_id": hit["chunk_id"],
                            "document_id": hit["document_id"],
                            "document_type": hit["document_type"],
                            "relevant": uuid.UUID(hit["chunk_id"]) in expected,
                            "score": hit["score"],
                            "dense_similarity": hit["dense_similarity"],
                            "bm25_score": hit["bm25_score"],
                            "content_preview": hit["content"][:160],
                        }
                        for rank, hit in enumerate(payload["hits"], start=1)
                    ],
                }
            )

    report = {
        "user_id": str(user_id),
        "query_count": len(cases),
        "k": k,
        "metrics": {
            f"Recall@{k}": recall_at_k(rankings, relevant, k=k),
            "MRR": mean_reciprocal_rank(rankings, relevant),
            f"nDCG@{k}": ndcg_at_k(rankings, relevant, k=k),
        },
        "queries": details,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return report


def _load_dataset(path: Path) -> dict[str, Any]:
    """Load a dataset, optionally extending another dataset in the same directory."""
    dataset = json.loads(path.read_text(encoding="utf-8"))
    base_name = dataset.pop("extends", None)
    if not base_name:
        return dataset
    base_path = path.parent / str(base_name)
    base = _load_dataset(base_path)
    if dataset.get("user_id") and dataset["user_id"] != base["user_id"]:
        raise ValueError("extended live datasets must use the same user_id")
    if dataset.get("k") and int(dataset["k"]) != int(base.get("k", 5)):
        raise ValueError("extended live datasets must use the same k")
    queries = [*base["queries"], *dataset.get("queries", [])]
    ids = [item["id"] for item in queries]
    if len(ids) != len(set(ids)):
        raise ValueError("live dataset query ids must be unique")
    return {**base, "queries": queries}


def main() -> None:
    args = _parse_args()
    report = evaluate(args)
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
    if args.output:
        print(f"Report -> {args.output}")


if __name__ == "__main__":
    main()
