"""Original knowledge file persistence tests."""

from __future__ import annotations

import uuid
from pathlib import Path

from job_radar.rag.files import KnowledgeFileStore


def test_file_store_uses_user_folder_hash_and_safe_name(tmp_path: Path) -> None:
    store = KnowledgeFileStore(str(tmp_path / "uploads"))
    user_id = uuid.uuid4()

    first = store.save(user_id, "../我的 简历?.pdf", b"original-pdf-bytes")
    duplicate = store.save(user_id, "../我的 简历?.pdf", b"original-pdf-bytes")

    assert first.created is True
    assert duplicate.created is False
    assert first.relative_path.startswith(f"{user_id}/")
    assert first.relative_path.endswith("_我的_简历_.pdf")
    assert first.absolute_path.read_bytes() == b"original-pdf-bytes"
