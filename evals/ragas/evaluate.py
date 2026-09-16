"""Evaluate prepared AI Job Radar answers with the current RAGAS metric API."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_DATASET = Path(__file__).with_name("runs") / "latest.json"
DEFAULT_OUTPUT = Path(__file__).with_name("reports") / "latest.json"
METRIC_NAMES = (
    "context_precision",
    "context_recall",
    "faithfulness",
    "factual_correctness",
    "answer_relevancy",
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Score a prepared dataset with RAGAS.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--judge-model", default=os.getenv("RAGAS_JUDGE_MODEL", "gpt-4o-mini")
    )
    parser.add_argument(
        "--embedding-model",
        default=os.getenv("RAGAS_EMBEDDING_MODEL", "text-embedding-3-small"),
    )
    return parser.parse_args()


def _load_samples(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(
            f"Dataset not found: {path}. Run evals/ragas/collect.py first."
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    return _validate_samples(payload)


def _validate_samples(payload: object) -> list[dict[str, Any]]:
    if not isinstance(payload, list) or not payload:
        raise ValueError("Dataset must be a non-empty JSON array.")
    required = ("id", "user_input", "response", "retrieved_contexts", "reference")
    validated: list[dict[str, Any]] = []
    for index, sample in enumerate(payload):
        if not isinstance(sample, dict):
            raise ValueError(f"Sample {index} must be a JSON object.")
        missing = [field for field in required if not sample.get(field)]
        if missing:
            raise ValueError(f"Sample {index} has empty or missing fields: {', '.join(missing)}")
        contexts = sample["retrieved_contexts"]
        if not isinstance(contexts, list) or not all(
            isinstance(context, str) and context.strip() for context in contexts
        ):
            raise ValueError(f"Sample {index}.retrieved_contexts must be non-empty strings.")
        validated.append(sample)
    return validated


def _create_metrics(judge_model: str, embedding_model: str) -> dict[str, Any]:
    try:
        from openai import AsyncOpenAI
        from ragas.embeddings.base import embedding_factory
        from ragas.llms import llm_factory
        from ragas.metrics.collections import (
            AnswerRelevancy,
            ContextPrecision,
            ContextRecall,
            FactualCorrectness,
            Faithfulness,
        )
    except ImportError as exc:
        raise RuntimeError('Missing eval dependencies. Run: pip install -e ".[eval]"') from exc

    api_key = os.getenv("RAGAS_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Set RAGAS_API_KEY or OPENAI_API_KEY before evaluation.")
    client_options: dict[str, str] = {"api_key": api_key}
    if base_url := os.getenv("RAGAS_BASE_URL"):
        client_options["base_url"] = base_url
    client = AsyncOpenAI(**client_options)
    llm = llm_factory(judge_model, client=client)
    embeddings = embedding_factory("openai", model=embedding_model, client=client)
    return {
        "context_precision": ContextPrecision(llm=llm),
        "context_recall": ContextRecall(llm=llm),
        "faithfulness": Faithfulness(llm=llm),
        "factual_correctness": FactualCorrectness(llm=llm),
        "answer_relevancy": AnswerRelevancy(llm=llm, embeddings=embeddings),
    }


async def _score_sample(sample: dict[str, Any], metrics: dict[str, Any]) -> dict[str, Any]:
    common = {
        "user_input": sample["user_input"],
        "response": sample["response"],
        "retrieved_contexts": sample["retrieved_contexts"],
        "reference": sample["reference"],
    }
    calls = {
        "context_precision": metrics["context_precision"].ascore(
            user_input=common["user_input"],
            reference=common["reference"],
            retrieved_contexts=common["retrieved_contexts"],
        ),
        "context_recall": metrics["context_recall"].ascore(
            user_input=common["user_input"],
            reference=common["reference"],
            retrieved_contexts=common["retrieved_contexts"],
        ),
        "faithfulness": metrics["faithfulness"].ascore(
            user_input=common["user_input"],
            response=common["response"],
            retrieved_contexts=common["retrieved_contexts"],
        ),
        "factual_correctness": metrics["factual_correctness"].ascore(
            response=common["response"], reference=common["reference"]
        ),
        "answer_relevancy": metrics["answer_relevancy"].ascore(
            user_input=common["user_input"], response=common["response"]
        ),
    }
    scored = await asyncio.gather(*calls.values())
    return {
        "id": sample["id"],
        "scores": {name: float(result.value) for name, result in zip(calls, scored, strict=True)},
    }


def _summarize(results: list[dict[str, Any]]) -> dict[str, float]:
    return {
        name: sum(float(item["scores"][name]) for item in results) / len(results)
        for name in METRIC_NAMES
    }


async def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    samples = _load_samples(args.dataset)
    metrics = _create_metrics(args.judge_model, args.embedding_model)
    results = []
    for sample in samples:
        results.append(await _score_sample(sample, metrics))
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset": str(args.dataset),
        "judge_model": args.judge_model,
        "embedding_model": args.embedding_model,
        "sample_count": len(results),
        "averages": _summarize(results),
        "samples": results,
    }


def main() -> None:
    args = _parse_args()
    report = asyncio.run(evaluate(args))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report["averages"], ensure_ascii=False, indent=2))
    print(f"Report -> {args.output}")


if __name__ == "__main__":
    main()
