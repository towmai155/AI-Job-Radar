"""Deterministic normalizers used by import and match logic."""

from __future__ import annotations

import hashlib
import re

KNOWN_SKILLS = (
    "python",
    "java",
    "golang",
    "fastapi",
    "django",
    "flask",
    "spring boot",
    "mysql",
    "postgresql",
    "redis",
    "docker",
    "kubernetes",
    "linux",
    "git",
    "langchain",
    "langgraph",
    "rag",
    "llm",
    "ai agent",
    "agent",
    "mcp",
    "tool use",
    "prompt engineering",
    "transformers",
    "openai",
    "deepseek",
    "pytorch",
    "tensorflow",
    "pandas",
    "sql",
    "react",
    "typescript",
)


def normalized_terms(items: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Normalize case and whitespace while preserving deterministic order."""
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        normalized = re.sub(r"\s+", " ", item.strip()).casefold()
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return tuple(result)


def content_hash(*parts: str) -> str:
    """Create a stable hash for per-user JD deduplication."""
    payload = "\n".join(re.sub(r"\s+", " ", part).strip().casefold() for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def extract_known_skills(text: str) -> tuple[str, ...]:
    """Extract a deliberately small, transparent set of common skill labels."""
    haystack = text.casefold()
    return tuple(skill for skill in KNOWN_SKILLS if skill in haystack)


def extract_responsibilities(text: str) -> tuple[str, ...]:
    """Keep bullet-like JD lines as deterministic responsibility evidence."""
    lines = [re.sub(r"^[\s\-•*\d.、]+", "", line).strip() for line in text.splitlines()]
    candidates = [line for line in lines if len(line) >= 12]
    return tuple(candidates[:8])
