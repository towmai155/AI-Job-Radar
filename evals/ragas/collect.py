"""Collect retrieval contexts and answers from a running AI Job Radar API."""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from pathlib import Path
from typing import Any

import httpx

DEFAULT_CASES = Path(__file__).with_name("cases.example.json")
DEFAULT_OUTPUT = Path(__file__).with_name("runs") / "latest.json"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect live RAG responses for later RAGAS evaluation."
    )
    parser.add_argument("--user-id", type=uuid.UUID, required=True, help="Dedicated eval user UUID")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--api-base-url", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--timeout", type=float, default=120.0)
    return parser.parse_args()


def _load_cases(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not payload:
        raise ValueError("Cases must be a non-empty JSON array.")
    required = {"id", "question", "reference"}
    for index, case in enumerate(payload):
        if not isinstance(case, dict) or any(not case.get(field) for field in required):
            raise ValueError(f"Case {index} must contain non-empty id, question and reference.")
    return payload


async def _collect_case(
    client: httpx.AsyncClient,
    user_id: uuid.UUID,
    case: dict[str, Any],
) -> dict[str, Any]:
    document_types = case.get("document_types", [])
    top_k = max(1, min(int(case.get("top_k", 8)), 12))
    search_response = await client.post(
        "rag/search",
        json={
            "user_id": str(user_id),
            "query": case["question"],
            "document_types": document_types,
            "top_k": top_k,
        },
    )
    search_response.raise_for_status()
    search_payload = search_response.json()

    answer_response = await client.post(
        "rag/answer",
        json={
            "user_id": str(user_id),
            "question": case["question"],
            "document_types": document_types,
            "top_k": min(top_k, 12),
        },
    )
    answer_response.raise_for_status()
    answer_payload = answer_response.json()
    return {
        "id": case["id"],
        "user_input": case["question"],
        "response": answer_payload["answer"],
        "retrieved_contexts": [hit["content"] for hit in search_payload["hits"]],
        "reference": case["reference"],
        "metadata": {
            "conversation_id": answer_payload["conversation_id"],
            "insufficient_evidence": answer_payload["insufficient_evidence"],
            "document_types": document_types,
            "retrieved_chunk_ids": [hit["chunk_id"] for hit in search_payload["hits"]],
            "cited_chunk_ids": [item["chunk_id"] for item in answer_payload["citations"]],
            "tools_used": answer_payload.get("tools_used", []),
        },
    }


async def collect(args: argparse.Namespace) -> list[dict[str, Any]]:
    cases = _load_cases(args.cases)
    async with httpx.AsyncClient(
        base_url=args.api_base_url.rstrip("/") + "/", timeout=args.timeout
    ) as client:
        return [await _collect_case(client, args.user_id, case) for case in cases]


def main() -> None:
    args = _parse_args()
    samples = asyncio.run(collect(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(samples, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Collected {len(samples)} samples -> {args.output}")


if __name__ == "__main__":
    main()
