"""Small-corpus BM25 and reciprocal-rank fusion."""

from __future__ import annotations

import logging
import math
import re
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from functools import lru_cache

import jieba

TOKEN_PATTERN = re.compile(r"(?:[a-z0-9+#.]|[\u4e00-\u9fff])+", re.IGNORECASE)
DOMAIN_TERMS = (
    "ai agent",
    "asyncio",
    "bm25",
    "bm25s",
    "fastapi",
    "langchain",
    "langgraph",
    "pgvector",
    "postgresql",
    "rag",
    "rrf",
    "sqlalchemy",
    "大模型",
    "岗位匹配",
    "混合检索",
    "模拟面试",
    "提示词",
    "向量检索",
    "异步编程",
    "智能体",
)


@lru_cache(maxsize=1)
def _tokenizer() -> jieba.Tokenizer:
    jieba.setLogLevel(logging.WARNING)
    tokenizer = jieba.Tokenizer()
    for term in DOMAIN_TERMS:
        tokenizer.add_word(term)
    return tokenizer


def tokenize(text: str) -> list[str]:
    words = _tokenizer().cut_for_search(text.casefold(), HMM=True)
    return [word for item in words if (word := item.strip()) and TOKEN_PATTERN.fullmatch(word)]


def bm25_rank(
    query: str,
    documents: Sequence[tuple[uuid.UUID, str]],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[tuple[uuid.UUID, float]]:
    if not documents:
        return []
    query_terms = set(tokenize(query))
    tokenized = [(document_id, tokenize(content)) for document_id, content in documents]
    average_length = sum(len(tokens) for _, tokens in tokenized) / len(tokenized) or 1.0
    document_frequency = Counter(
        term for _, tokens in tokenized for term in query_terms.intersection(tokens)
    )
    ranked: list[tuple[uuid.UUID, float]] = []
    for document_id, tokens in tokenized:
        frequencies = Counter(tokens)
        score = 0.0
        for term in query_terms:
            frequency = frequencies[term]
            if not frequency:
                continue
            frequency_count = document_frequency[term]
            inverse_frequency = math.log(
                1 + (len(tokenized) - frequency_count + 0.5) / (frequency_count + 0.5)
            )
            denominator = frequency + k1 * (1 - b + b * len(tokens) / average_length)
            score += inverse_frequency * frequency * (k1 + 1) / denominator
        if score > 0:
            ranked.append((document_id, score))
    return sorted(ranked, key=lambda item: (-item[1], str(item[0])))


def reciprocal_rank_fusion(
    rankings: Iterable[Sequence[uuid.UUID]], *, k: int = 60
) -> list[tuple[uuid.UUID, float]]:
    if k <= 0:
        raise ValueError("RRF k must be positive")
    scores: dict[uuid.UUID, float] = {}
    first_seen: dict[uuid.UUID, int] = {}
    sequence = 0
    for ranking in rankings:
        seen_in_ranking: set[uuid.UUID] = set()
        rank = 0
        for item_id in ranking:
            if item_id in seen_in_ranking:
                continue
            seen_in_ranking.add(item_id)
            rank += 1
            first_seen.setdefault(item_id, sequence)
            sequence += 1
            scores[item_id] = scores.get(item_id, 0.0) + 1 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], first_seen[item[0]], str(item[0])))
