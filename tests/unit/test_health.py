"""Unit tests for process-level health endpoints."""

from fastapi.testclient import TestClient

from apps.api.main import create_app
from job_radar.core.config import Settings


def test_live_health_does_not_require_infrastructure() -> None:
    client = TestClient(create_app(Settings()))

    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
