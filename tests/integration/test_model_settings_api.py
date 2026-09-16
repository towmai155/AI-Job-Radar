"""Runtime model settings are live backend configuration, not frontend-only state."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings


def test_model_settings_can_be_saved_tested_and_used_for_reindex() -> None:
    app = create_app(Settings())
    user_id = uuid.uuid4()

    with TestClient(app) as client:
        initial = client.get("/api/v1/model-settings")
        saved = client.put(
            "/api/v1/model-settings",
            json={
                "chat_provider": "fake",
                "chat_base_url": "",
                "chat_model": "",
                "embedding_provider": "fake",
                "embedding_base_url": "",
                "embedding_model": "",
                "embedding_dimensions": 512,
            },
        )
        tested = client.post("/api/v1/model-settings/test")
        reindexed = client.post(
            "/api/v1/model-settings/reindex", json={"user_id": str(user_id)}
        )

    assert initial.status_code == 200
    assert initial.json()["chat_provider"] == "fake"
    assert initial.json()["embedding_provider"] == "fake"
    assert "chat_api_key" not in initial.json()
    assert saved.status_code == 200
    assert tested.json() == {"chat": "deterministic", "embedding": "deterministic"}
    assert reindexed.json() == {"reindexed_chunks": 0}
