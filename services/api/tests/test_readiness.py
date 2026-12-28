"""Tests for dependency readiness reporting."""

from fastapi.testclient import TestClient

from app import readiness
from app.main import app


client = TestClient(app)


def test_readiness_success(monkeypatch):
    monkeypatch.setattr(
        readiness, "check_database", lambda: True
    )
    monkeypatch.setattr(
        readiness, "check_redis", lambda: True
    )

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "service": "fahemni-api",
        "checks": {
            "postgres": True,
            "redis": True,
        },
    }


def test_readiness_database_failure(monkeypatch):
    monkeypatch.setattr(
        readiness, "check_database", lambda: False
    )
    monkeypatch.setattr(
        readiness, "check_redis", lambda: True
    )

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert response.json()["checks"]["postgres"] is False


def test_readiness_redis_failure(monkeypatch):
    monkeypatch.setattr(
        readiness, "check_database", lambda: True
    )
    monkeypatch.setattr(
        readiness, "check_redis", lambda: False
    )

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["checks"]["redis"] is False


def test_liveness_remains_available(monkeypatch):
    monkeypatch.setattr(
        readiness, "check_database", lambda: False
    )
    monkeypatch.setattr(
        readiness, "check_redis", lambda: False
    )

    response = client.get("/health")

    assert response.status_code == 200