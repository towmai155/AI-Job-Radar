"""Local persistence for original knowledge files."""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StoredKnowledgeFile:
    absolute_path: Path
    relative_path: str
    created: bool


class KnowledgeFileStore:
    def __init__(self, root: str) -> None:
        self._root = Path(root).resolve()

    def save(self, user_id: uuid.UUID, file_name: str, data: bytes) -> StoredKnowledgeFile:
        safe_name = _safe_file_name(file_name)
        digest = hashlib.sha256(data).hexdigest()
        user_directory = self._root / str(user_id)
        target = user_directory / f"{digest[:16]}_{safe_name}"
        relative = target.relative_to(self._root).as_posix()
        if target.exists():
            return StoredKnowledgeFile(target, relative, False)

        user_directory.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(f"{target.suffix}.tmp")
        temporary.write_bytes(data)
        os.replace(temporary, target)
        return StoredKnowledgeFile(target, relative, True)

    @staticmethod
    def remove_if_created(stored: StoredKnowledgeFile) -> None:
        if stored.created:
            stored.absolute_path.unlink(missing_ok=True)

    def resolve(self, relative_path: str) -> Path:
        target = (self._root / relative_path).resolve()
        if not target.is_relative_to(self._root):
            raise ValueError("knowledge file path is outside the storage directory")
        return target


def _safe_file_name(file_name: str) -> str:
    name = Path(file_name or "knowledge.txt").name.strip()
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    cleaned = re.sub(r"\s+", "_", cleaned).strip(" ._")
    return cleaned[:160] or "knowledge.txt"
