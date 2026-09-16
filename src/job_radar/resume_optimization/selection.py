"""Shared eligibility rules for resume optimization."""

from __future__ import annotations

from collections.abc import Mapping


def is_resume_file(title: str, metadata: Mapping[str, object]) -> bool:
    """Only files explicitly named as a resume may be sent for rewriting."""
    file_name = metadata.get("file_name")
    return "简历" in title or "简历" in str(file_name or "")
