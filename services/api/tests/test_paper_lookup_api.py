
from fastapi.testclient import TestClient

from app.main import app
from app.routers import papers
from app.services.arxiv import ArxivError
from app.services.crossref import CrossrefError


client = TestClient(app)


def test_doi_lookup_success(monkeypatch):
    async def fake_lookup(doi):
        assert doi == "10.1234/example"
        return {
            "doi": doi,
            "title": "Example Paper",
            "authors": ["Jane Smith"],
        }

    monkeypatch.setattr(papers, "lookup_doi", fake_lookup)

    response = client.get("/papers/lookup/doi/10.1234/example")

    assert response.status_code == 200
    assert response.json()["title"] == "Example Paper"


def test_arxiv_lookup_success(monkeypatch):
    async def fake_lookup(arxiv_id):
        assert arxiv_id == "1706.03762"
        return {
            "arxiv_id": arxiv_id,
            "title": "Attention Is All You Need",
        }

    monkeypatch.setattr(papers, "lookup_arxiv", fake_lookup)

    response = client.get("/papers/lookup/arxiv/1706.03762")

    assert response.status_code == 200
    assert response.json()["arxiv_id"] == "1706.03762"


def test_invalid_doi():
    response = client.get("/papers/lookup/doi/invalid")

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid DOI"


def test_invalid_arxiv_id():
    response = client.get("/papers/lookup/arxiv/invalid")

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid arXiv ID"


def test_missing_doi(monkeypatch):
    async def fake_lookup(doi):
        raise CrossrefError("Paper not found")

    monkeypatch.setattr(papers, "lookup_doi", fake_lookup)

    response = client.get("/papers/lookup/doi/10.1234/missing")

    assert response.status_code == 404


def test_missing_arxiv_paper(monkeypatch):
    async def fake_lookup(arxiv_id):
        raise ArxivError("Paper not found")

    monkeypatch.setattr(papers, "lookup_arxiv", fake_lookup)

    response = client.get("/papers/lookup/arxiv/1706.03762")

    assert response.status_code == 404


def test_crossref_service_failure(monkeypatch):
    async def fake_lookup(doi):
        raise CrossrefError("Crossref request failed")

    monkeypatch.setattr(papers, "lookup_doi", fake_lookup)

    response = client.get("/papers/lookup/doi/10.1234/example")

    assert response.status_code == 502


def test_arxiv_service_failure(monkeypatch):
    async def fake_lookup(arxiv_id):
        raise ArxivError("arXiv request failed")

    monkeypatch.setattr(papers, "lookup_arxiv", fake_lookup)

    response = client.get("/papers/lookup/arxiv/1706.03762")

    assert response.status_code == 502

