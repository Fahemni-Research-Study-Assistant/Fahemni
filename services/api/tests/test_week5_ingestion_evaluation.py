"""Week 5: deterministic identifier, access, parsing and source-link evaluation.

Run from services/api with a migrated disposable PostgreSQL test database:
    python -m pytest tests/test_week5_ingestion_evaluation.py -v
"""
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.routers import paper_lookup
from app.services import fulltext

FIXTURES = Path(__file__).parent / "fixtures"
PDF = FIXTURES / "sample_multi_page.pdf"


def test_evaluation_upload_preserves_page_source_links(client):
    response = client.post(
        "/papers", files={"file": ("evaluation.pdf", PDF.read_bytes(), "application/pdf")}
    )
    assert response.status_code == 200, response.text
    paper_id = response.json()["paper_id"]

    stored = client.get(f"/papers/{paper_id}")
    assert stored.status_code == 200, stored.text
    body = stored.json()
    assert body["paper_id"] == paper_id
    assert body["page_count"] == 3
    assert len(body["passages"]) == 3
    assert [p["page_number"] for p in body["passages"]] == [1, 2, 3]
    assert [p["source_id"] for p in body["passages"]] == [
        f"{paper_id}:p{n}" for n in (1, 2, 3)
    ]
    # Exact expected extraction for the committed, deterministic three-page fixture.
    assert [p["text"] for p in body["passages"]] == [
        "Page 1: Introduction to machine learning.\n",
        "Page 2: Research methodology.\n",
        "Page 3: Experimental results.\n",
    ]


def test_evaluation_duplicate_pdf_has_stable_identity(client):
    pdf = PDF.read_bytes()
    first = client.post("/papers", files={"file": ("first.pdf", pdf, "application/pdf")})
    second = client.post("/papers", files={"file": ("second.pdf", pdf, "application/pdf")})
    assert first.status_code == second.status_code == 200
    assert first.json()["status"] == "stored"
    assert second.json()["status"] == "duplicate"
    assert first.json()["paper_id"] == second.json()["paper_id"]


def test_evaluation_doi_import_links_to_same_uploaded_pdf(client, monkeypatch):
    pdf = PDF.read_bytes()
    lookup = AsyncMock(return_value={
        "title": "Offline evaluation paper", "pdf_url": "https://example.org/eval.pdf"
    })
    acquire = AsyncMock(return_value=pdf)
    monkeypatch.setattr(paper_lookup, "lookup_doi", lookup)
    monkeypatch.setattr(paper_lookup, "acquire_pdf", acquire)

    imported = client.post("/papers/import", json={"doi": "10.1234/WEEK5"})
    assert imported.status_code == 200, imported.text
    same_doi = client.post("/papers/import", json={"doi": "https://doi.org/10.1234/week5"})
    assert same_doi.status_code == 200, same_doi.text
    assert same_doi.json()["status"] == "duplicate"
    assert same_doi.json()["paper_id"] == imported.json()["paper_id"]
    assert acquire.await_count == 1

    uploaded = client.post("/papers", files={"file": ("local.pdf", pdf, "application/pdf")})
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["paper_id"] == imported.json()["paper_id"]


def test_evaluation_arxiv_import_reuses_canonical_identifier(client, monkeypatch):
    lookup = AsyncMock(return_value={
        "title": "Offline arXiv evaluation", "pdf_url": "https://example.org/arxiv.pdf"
    })
    acquire = AsyncMock(return_value=PDF.read_bytes())
    monkeypatch.setattr(paper_lookup, "lookup_arxiv", lookup)
    monkeypatch.setattr(paper_lookup, "acquire_pdf", acquire)

    first = client.post("/papers/import", json={"arxiv_id": "1706.03762v2"})
    second = client.post("/papers/import", json={"arxiv_id": "1706.03762v3"})
    assert first.status_code == second.status_code == 200
    assert second.json()["status"] == "duplicate"
    assert first.json()["paper_id"] == second.json()["paper_id"]
    assert acquire.await_count == 1


@pytest.mark.parametrize("content,content_type,expected", [
    (b"", "application/pdf", 422),
    (b"not a pdf", "application/pdf", 422),
    (b"%PDF-invalid-content", "application/pdf", 422),
    (b"hello", "text/plain", 415),
])
def test_evaluation_invalid_pdf_returns_controlled_error(client, content, content_type, expected):
    result = client.post(
        "/papers", files={"file": ("bad.pdf", content, content_type)}
    )
    assert result.status_code == expected, result.text
    assert "detail" in result.json()


@pytest.mark.parametrize("payload", [
    {},
    {"doi": "10.1234/foo", "arxiv_id": "1706.03762"},
    {"doi": "not-a-doi"},
    {"arxiv_id": "invalid"},
])
def test_evaluation_invalid_remote_identifier_is_controlled(client, payload):
    result = client.post("/papers/import", json=payload)
    assert result.status_code == 400, result.text
    assert "detail" in result.json()


def test_evaluation_remote_transport_failure_is_502(client, monkeypatch):
    monkeypatch.setattr(paper_lookup, "acquire_pdf", AsyncMock(side_effect=TimeoutError("offline")))
    response = client.post("/papers/import", json={"url": "https://example.org/paper.pdf"})
    assert response.status_code == 502, response.text


def test_evaluation_unknown_paper_returns_404(client):
    result = client.get(f"/papers/{uuid4()}")
    assert result.status_code == 404, result.text


@pytest.mark.parametrize(
    "upstream_status,content_type,expected_status",
    [
        (200, "application/pdf", "accessible"),
        (403, "text/html", "restricted"),
        (404, "text/html", "unavailable"),
        (200, "text/html", "unknown"),
    ],
)
def test_evaluation_fulltext_access_statuses(
    client, monkeypatch, upstream_status, content_type, expected_status
):
    """Exercise the real full-text status classifier without external HTTP/DNS."""
    url = "https://example.org/paper.pdf"
    parsed = fulltext.urlsplit(url)
    public_address = (2, 1, 6, "", ("93.184.216.34", 443))
    monkeypatch.setattr(fulltext, "_resolve", lambda value: (parsed, public_address))

    connection = Mock()
    response = connection.getresponse.return_value
    response.status = upstream_status
    response.getheader.side_effect = lambda name, default=None: (
        content_type if name == "Content-Type" else default
    )
    monkeypatch.setattr(fulltext, "_PinnedHTTPS", lambda *args: connection)

    result = client.post("/papers/fulltext/check", json={"url": url})

    assert result.status_code == 200, result.text
    assert result.json() == {"status": expected_status, "url": url}
    connection.request.assert_called_once_with(
        "HEAD",
        "/paper.pdf",
        headers={"Accept": "application/pdf", "Accept-Encoding": "identity"},
    )
    connection.close.assert_called()
