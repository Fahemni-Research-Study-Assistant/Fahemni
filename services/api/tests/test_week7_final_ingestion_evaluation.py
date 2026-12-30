"""Week 7: reproducible final ingestion/access evaluation (Issue #31).

Run in services/api with an Alembic-migrated disposable PostgreSQL database:
    python -m pytest tests/test_week7_final_ingestion_evaluation.py -v --tb=short

External DOI/arXiv network responses are mocked; stored-paper tests use the test DB.
"""
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from app.routers import imports, paper_lookup
from redis.exceptions import ConnectionError as RedisConnectionError

FIXTURES = Path(__file__).parent / "fixtures"
PDF = FIXTURES / "sample_multi_page.pdf"
BLANK_PDF = FIXTURES / "sample_blank_page.pdf"


def upload(client, data, filename="study.pdf", content_type="application/pdf"):
    return client.post("/papers", files={"file": (filename, data, content_type)})


def test_final_pdf_roundtrip_preserves_page_and_source_contract(client):
    uploaded = upload(client, PDF.read_bytes())
    assert uploaded.status_code == 200, uploaded.text
    result = uploaded.json()
    UUID(result["paper_id"])
    assert result["status"] == "stored"

    fetched = client.get(f"/papers/{result['paper_id']}")
    assert fetched.status_code == 200, fetched.text
    body = fetched.json()
    assert body["page_count"] == len(body["passages"]) == 3
    assert [p["page_number"] for p in body["passages"]] == [1, 2, 3]
    for i, page in enumerate(body["passages"], 1):
        UUID(page["passage_id"])
        assert page["passage_number"] == i
        assert page["source_id"] == f"{result['paper_id']}:p{i}"
        assert page["text"].strip()


def test_final_repeat_upload_preserves_identity_and_anchors(client):
    first = upload(client, PDF.read_bytes(), "a.pdf")
    second = upload(client, PDF.read_bytes(), "b.pdf")
    assert first.status_code == second.status_code == 200
    assert first.json()["status"] == "stored"
    assert second.json()["status"] == "duplicate"
    assert first.json()["paper_id"] == second.json()["paper_id"]
    paper_id = first.json()["paper_id"]
    fetched = client.get(f"/papers/{paper_id}")
    assert fetched.status_code == 200
    assert all(p["source_id"].startswith(f"{paper_id}:p") for p in fetched.json()["passages"])


def test_final_blank_page_is_preserved_as_empty_text(client):
    result = upload(client, BLANK_PDF.read_bytes(), "blank.pdf")
    assert result.status_code == 200, result.text
    fetched = client.get(f"/papers/{result.json()['paper_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["passages"][0]["text"] == ""


def test_final_doi_network_import_reuses_local_upload(client, monkeypatch):
    data = PDF.read_bytes()
    lookup = AsyncMock(return_value={"title": "Offline final evaluation", "pdf_url": "https://example.org/file.pdf"})
    acquire = AsyncMock(return_value=data)
    monkeypatch.setattr(paper_lookup, "lookup_doi", lookup)
    monkeypatch.setattr(paper_lookup, "acquire_pdf", acquire)

    local = upload(client, data, "local.pdf")
    remote = client.post("/papers/import", json={"doi": "10.1234/WEEK7"})
    repeated = client.post("/papers/import", json={"doi": "https://doi.org/10.1234/week7"})
    assert local.status_code == remote.status_code == repeated.status_code == 200
    assert local.json()["paper_id"] == remote.json()["paper_id"] == repeated.json()["paper_id"]
    assert repeated.json()["status"] == "duplicate"
    assert acquire.await_count == 1


def test_final_arxiv_versions_share_canonical_paper(client, monkeypatch):
    lookup = AsyncMock(return_value={"title": "Offline arXiv fixture", "pdf_url": "https://example.org/arxiv.pdf"})
    acquire = AsyncMock(return_value=PDF.read_bytes())
    monkeypatch.setattr(paper_lookup, "lookup_arxiv", lookup)
    monkeypatch.setattr(paper_lookup, "acquire_pdf", acquire)
    first = client.post("/papers/import", json={"arxiv_id": "1706.03762v2"})
    second = client.post("/papers/import", json={"arxiv_id": "1706.03762v3"})
    assert first.status_code == second.status_code == 200
    assert first.json()["paper_id"] == second.json()["paper_id"]
    assert second.json()["status"] == "duplicate"
    assert acquire.await_count == 1


@pytest.mark.parametrize("data,ctype,status", [
    (b"", "application/pdf", 422),
    (b"not a PDF", "application/pdf", 422),
    (b"%PDF-invalid-content", "application/pdf", 422),
    (b"notes", "text/plain", 415),
])
def test_final_invalid_upload_has_controlled_response(client, data, ctype, status):
    result = upload(client, data, "invalid.pdf", ctype)
    assert result.status_code == status, result.text
    assert isinstance(result.json()["detail"], str)


@pytest.mark.parametrize("identifier,status", [("not-a-uuid", 422), (str(uuid4()), 404)])
def test_final_invalid_or_missing_paper_is_controlled(client, identifier, status):
    result = client.get(f"/papers/{identifier}")
    assert result.status_code == status, result.text


def test_final_remote_transport_error_is_502_without_exception_leak(client, monkeypatch):
    monkeypatch.setattr(paper_lookup, "acquire_pdf", AsyncMock(side_effect=TimeoutError("private upstream endpoint")))
    result = client.post("/papers/import", json={"url": "https://example.org/paper.pdf"})
    assert result.status_code == 502
    assert "private upstream endpoint" not in result.text


def test_final_import_session_is_created_and_readable(client):
    # Requires local Redis configured via REDIS_URL; clean up only this test's keys.
    from app.services.import_progress import get_redis

    result = client.post("/papers/imports", json={"total": 2})
    assert result.status_code == 201, result.text
    import_id = result.json()["import_id"]
    try:
        progress = client.get(f"/papers/imports/{import_id}")
        assert progress.status_code == 200, progress.text
        assert progress.json()["total"] == 2
        assert progress.json()["processed"] == 0
        assert progress.json()["pending"] == 2
    finally:
        get_redis().delete(f"import:{import_id}", f"import:{import_id}:files", f"import:{import_id}:jobs")


def test_final_missing_import_session_is_404(client):
    result = client.get(f"/papers/imports/{uuid4()}")
    assert result.status_code == 404, result.text


def test_final_import_outage_is_safe_503(client, monkeypatch):
    monkeypatch.setattr(imports, "create_import", lambda _total, _owner: (_ for _ in ()).throw(RedisConnectionError("secret redis URL")))
    result = client.post("/papers/imports", json={"total": 1})
    assert result.status_code == 503
    assert "secret redis URL" not in result.text
