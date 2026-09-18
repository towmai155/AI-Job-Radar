"""Persistence for M5 generated content, separate from professional business data."""

from __future__ import annotations

import hashlib
import json
import uuid

from sqlalchemy import select

from job_radar.db.models import ProfessionalArtifactRecord


class ProfessionalArtifactStore:
    def __init__(self, uow_factory) -> None:
        self._uow = uow_factory

    async def save(self, user_id: uuid.UUID, task_id: uuid.UUID | None, kind: str,
                   target: dict[str, object], content: dict[str, object]) -> dict[str, object]:
        canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        async with self._uow() as uow:
            row = ProfessionalArtifactRecord(user_id=user_id, task_id=task_id, kind=kind,
                target=target, content=content, content_hash=digest)
            uow.session.add(row)
            await uow.session.flush()
            return {"id": str(row.id), "kind": row.kind, "target": row.target,
                    "content": row.content, "content_hash": row.content_hash,
                    "saved_to_business_record": row.business_record_id is not None,
                    "business_record_id": str(row.business_record_id) if row.business_record_id else None}

    async def get(self, user_id: uuid.UUID, artifact_id: uuid.UUID) -> dict[str, object] | None:
        async with self._uow() as uow:
            row = await uow.session.scalar(select(ProfessionalArtifactRecord).where(
                ProfessionalArtifactRecord.id == artifact_id, ProfessionalArtifactRecord.user_id == user_id))
            if row is None:
                return None
            return {"id": str(row.id), "kind": row.kind, "target": row.target,
                    "content": row.content, "content_hash": row.content_hash,
                    "saved_to_business_record": row.business_record_id is not None,
                    "business_record_id": str(row.business_record_id) if row.business_record_id else None}
