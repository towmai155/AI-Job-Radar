"""Provider-neutral embedding contract and deterministic local implementation."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from job_radar.llm.budget import TaskBudgetContext

TOKEN_PATTERN = re.compile(r"[a-z0-9+#.]+|[\u4e00-\u9fff]", re.IGNORECASE)


class EmbeddingPort(Protocol):
    dimensions: int

    async def embed_documents(self, texts: list[str], *, budget: TaskBudgetContext | None = None) -> list[list[float]]: ...

    async def embed_query(self, text: str, *, budget: TaskBudgetContext | None = None) -> list[float]: ...


class FakeEmbedding:
    """Stable offline embeddings for development and tests.

    It hashes lexical features into a normalized vector so the complete
    pgvector path runs without downloading a model or calling a paid API.
    """

    def __init__(self, dimensions: int = 512) -> None:
        if dimensions < 8:
            raise ValueError("embedding dimensions must be at least 8")
        self.dimensions = dimensions

    async def embed_documents(self, texts: list[str], *, budget: TaskBudgetContext | None = None) -> list[list[float]]:
        if budget is not None:
            budget.reserve("embedding")
        return [self._embed(text) for text in texts]

    async def embed_query(self, text: str, *, budget: TaskBudgetContext | None = None) -> list[float]:
        return (await self.embed_documents([text], budget=budget))[0]

    def _embed(self, text: str) -> list[float]:
        tokens = TOKEN_PATTERN.findall(text.casefold())
        features = tokens + [
            f"{left}:{right}" for left, right in zip(tokens, tokens[1:], strict=False)
        ]
        vector = [0.0] * self.dimensions
        for feature in features:
            digest = hashlib.sha256(feature.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(value * value for value in vector))
        return [value / norm for value in vector] if norm else vector
