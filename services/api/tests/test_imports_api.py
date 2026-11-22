
import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError

from app.main import app
from app.routers import imports

client = TestClient(app)


def test_create_import_session(monkeypatch):
    monkeypatch.setattr(
        imports,
        "create_import",
        lambda total: "test-import-123",
    )

    response = client.post(
        "/papers/imports",
        json={"total": 1000},
    )

    assert response.status_code == 201
    assert response.json() == {
        "import_id": "test-import-123",
        "total": 1000,
        "status": "created",
    }


@pytest.mark.parametrize("total", [0, -1, 100001])
def test_invalid_import_total(total):
    response = client.post(
        "/papers/imports",
        json={"total": total},
    )

    assert response.status_code == 422


def test_get_import_progress(monkeypatch):
    expected = {
        "import_id": "test-import-123",
        "total": 1000,
        "processed": 670,
        "imported": 650,
        "duplicates": 15,
        "failed": 5,
        "pending": 330,
        "progress_percent": 67.0,
    }

    monkeypatch.setattr(
        imports,
        "get_import_progress",
        lambda import_id: expected,
    )

    response = client.get("/papers/imports/test-import-123")

    assert response.status_code == 200
    assert response.json() == expected


def test_missing_import(monkeypatch):
    def missing(import_id):
        raise ValueError("Import session not found")

    monkeypatch.setattr(imports, "get_import_progress", missing)

    response = client.get("/papers/imports/nonexistent")

    assert response.status_code == 404


def test_redis_unavailable(monkeypatch):
    def unavailable(total):
        raise ConnectionError("Redis unavailable")

    monkeypatch.setattr(imports, "create_import", unavailable)

    response = client.post(
        "/papers/imports",
        json={"total": 10},
    )

    assert response.status_code == 503

def test_get_import_file_statuses_success(monkeypatch):
    from app.routers import imports

    import_id = "test-import-123"

    monkeypatch.setattr(
        imports,
        "get_import_files",
        lambda session_id: {
            "import_id": session_id,
            "files": [
                {"file_id": "file-1", "status": "imported"},
                {"file_id": "file-2", "status": "queued"},
            ],
        },
    )

    response = client.get(
        f"/papers/imports/{import_id}/files"
    )

    assert response.status_code == 200
    assert response.json()["import_id"] == import_id
    assert len(response.json()["files"]) == 2
    assert response.json()["files"][0]["status"] == "imported"
    assert response.json()["files"][1]["status"] == "queued"


def test_get_import_file_statuses_missing(monkeypatch):
    from app.routers import imports

    def missing_import(session_id):
        raise ValueError("Import session not found")

    monkeypatch.setattr(
        imports,
        "get_import_files",
        missing_import,
    )

    response = client.get(
        "/papers/imports/nonexistent/files"
    )

    assert response.status_code == 404
