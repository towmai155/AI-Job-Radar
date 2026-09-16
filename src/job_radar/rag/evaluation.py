"""Deterministic ranking metrics for the fixed local RAG evaluation set."""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence


def recall_at_k(
    rankings: Sequence[Sequence[uuid.UUID]],
    relevant: Sequence[set[uuid.UUID]],
    *,
    k: int,
) -> float:
    _validate(rankings, relevant, k)
    return sum(
        len(set(ranking[:k]) & expected) / len(expected)
        for ranking, expected in zip(rankings, relevant, strict=True)
    ) / len(rankings)


def mean_reciprocal_rank(
    rankings: Sequence[Sequence[uuid.UUID]], relevant: Sequence[set[uuid.UUID]]
) -> float:
    _validate(rankings, relevant, 1)
    total = 0.0
    for ranking, expected in zip(rankings, relevant, strict=True):
        total += next(
            (
                1 / position
                for position, item_id in enumerate(ranking, start=1)
                if item_id in expected
            ),
            0.0,
        )
    return total / len(rankings)


def ndcg_at_k(
    rankings: Sequence[Sequence[uuid.UUID]],
    relevant: Sequence[set[uuid.UUID]],
    *,
    k: int,
) -> float:
    _validate(rankings, relevant, k)
    total = 0.0
    for ranking, expected in zip(rankings, relevant, strict=True):
        gain = sum(
            1 / math.log2(position + 1)
            for position, item_id in enumerate(ranking[:k], start=1)
            if item_id in expected
        )
        ideal = sum(1 / math.log2(position + 1) for position in range(1, min(k, len(expected)) + 1))
        total += gain / ideal
    return total / len(rankings)


def _validate(
    rankings: Sequence[Sequence[uuid.UUID]], relevant: Sequence[set[uuid.UUID]], k: int
) -> None:
    if not rankings or len(rankings) != len(relevant):
        raise ValueError("rankings and relevance sets must be non-empty and equally sized")
    if k <= 0:
        raise ValueError("k must be positive")
    if any(not expected for expected in relevant):
        raise ValueError("every query must have at least one relevant document")
