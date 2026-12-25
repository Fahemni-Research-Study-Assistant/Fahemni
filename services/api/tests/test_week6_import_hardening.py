"""Week 6 regression evaluation: paper access, study scope, and import failures.

Run: python -m pytest tests/test_week6_import_hardening.py -v --tb=short
Uses the repository's isolated PostgreSQL test database through conftest.py.
No live DOI/arXiv requests, LLM calls, or real Redis state are required.
"""

from uuid import uuid4

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from app.routers import imports, papers, rag
from app.services import study_store


@pytest.mark.parametrize(
    "suffix",
    ["", "/notes", "/jargon", "/concepts", "/saved-concept-graph"],
)
def test_unavailable_paper_returns_404(client, suffix):
    response = client.get(f"/papers/{uuid4()}{suffix}")
    assert response.status_code == 404, response.text


@pytest.mark.parametrize("suffix", ["", "/notes", "/concepts"])
def test_invalid_paper_identifier_returns_422(client, suffix):
    response = client.get(f"/papers/not-a-uuid{suffix}")
    assert response.status_code == 422, response.text


def test_paper_database_failure_is_safe_503(client, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise OperationalError("SELECT", {}, RuntimeError("private credentials"))

    monkeypatch.setattr(papers, "get_stored_paper", unavailable)
    response = client.get(f"/papers/{uuid4()}")
    assert response.status_code == 503, response.text
    assert "private credentials" not in response.text


def test_study_database_failure_is_safe_503(client, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise OperationalError("SELECT", {}, RuntimeError("private credentials"))

    monkeypatch.setattr(study_store, "require_paper", unavailable)
    response = client.get(f"/papers/{uuid4()}/notes")
    assert response.status_code == 503, response.text
    assert "private credentials" not in response.text


def test_rag_database_failure_is_safe_503(client, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise OperationalError("SELECT", {}, RuntimeError("private credentials"))

    monkeypatch.setattr(rag, "get_stored_paper", unavailable)
    response = client.post(f"/papers/{uuid4()}/ask", json={"question": "What is this?"})
    assert response.status_code == 503, response.text
    assert "private credentials" not in response.text


@pytest.mark.parametrize("total", [0, -1, 100001])
def test_invalid_import_session_size_is_rejected(client, total):
    response = client.post("/papers/imports", json={"total": total})
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("suffix", ["", "/files"])
def test_missing_import_session_is_404(client, monkeypatch, suffix):
    def missing(*_args, **_kwargs):
        raise ValueError("Import session not found")

    monkeypatch.setattr(imports, "get_import_files" if suffix else "get_import_progress", missing)
    response = client.get(f"/papers/imports/{uuid4()}{suffix}")
    assert response.status_code == 404, response.text


@pytest.mark.parametrize("suffix", ["", "/files"])
def test_import_progress_outage_is_safe_503(client, monkeypatch, suffix):
    def unavailable(*_args, **_kwargs):
        raise RedisConnectionError("redis://private-internal-host:6379")

    monkeypatch.setattr(imports, "get_import_files" if suffix else "get_import_progress", unavailable)
    response = client.get(f"/papers/imports/{uuid4()}{suffix}")
    assert response.status_code == 503, response.text
    assert "private-internal-host" not in response.text


def test_import_session_create_outage_is_safe_503(client, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise RedisConnectionError("redis://private-internal-host:6379")

    monkeypatch.setattr(imports, "create_import", unavailable)
    response = client.post("/papers/imports", json={"total": 1})
    assert response.status_code == 503, response.text
    assert "private-internal-host" not in response.text
