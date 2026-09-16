"""Lightweight query rewriting with an adapter-friendly contract."""

from __future__ import annotations

from typing import Protocol

from job_radar.rag.scoring import tokenize


class QueryRewriter(Protocol):
    async def rewrite(self, query: str) -> list[str]: ...

    async def expand(self, query: str) -> list[str]: ...


class SimpleQueryRewriter:
    async def rewrite(self, query: str) -> list[str]:
        normalized = " ".join(tokenize(query))
        return _unique([query.strip(), normalized])

    async def expand(self, query: str) -> list[str]:
        return _unique([query.strip(), f"{query.strip()} 技能 项目 经验 职位要求"])


def _unique(queries: list[str]) -> list[str]:
    return list(dict.fromkeys(query for query in queries if query))
