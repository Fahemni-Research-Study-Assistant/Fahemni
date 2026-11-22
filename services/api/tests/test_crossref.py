
import asyncio

import httpx
import pytest

from app.services.crossref import CrossrefError, lookup_doi


def mock_response(request):
    doi = request.url.path.split("/works/", 1)[-1]

    if doi == "10.1234/missing":
        return httpx.Response(404, json={"message": "Not found"})

    return httpx.Response(
        200,
        json={
            "message": {
                "DOI": "10.1234/example",
                "title": ["Example Research Paper"],
                "author": [
                    {"given": "Jane", "family": "Smith"},
                    {"given": "John", "family": "Doe"},
                ],
                "published": {"date-parts": [[2024, 5, 12]]},
                "URL": "https://doi.org/10.1234/example",
            }
        },
    )


def test_lookup_doi(monkeypatch):
    original_client = httpx.AsyncClient

    def mock_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(mock_response)
        return original_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)

    result = asyncio.run(lookup_doi("10.1234/example"))

    assert result["doi"] == "10.1234/example"
    assert result["title"] == "Example Research Paper"
    assert result["authors"] == ["Jane Smith", "John Doe"]
    assert result["publication_date"] == [2024, 5, 12]
    assert result["url"] == "https://doi.org/10.1234/example"


@pytest.mark.parametrize(
    "doi",
    ["", "invalid", "1234/example", "10.abc/example"],
)
def test_invalid_doi(doi):
    with pytest.raises(ValueError, match="Invalid DOI"):
        asyncio.run(lookup_doi(doi))


def test_missing_paper(monkeypatch):
    original_client = httpx.AsyncClient

    def mock_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(mock_response)
        return original_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)

    with pytest.raises(CrossrefError, match="Paper not found"):
        asyncio.run(lookup_doi("10.1234/missing"))


def test_network_error(monkeypatch):
    original_client = httpx.AsyncClient

    def failing_response(request):
        raise httpx.ConnectError("Connection failed", request=request)

    def mock_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(failing_response)
        return original_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)

    with pytest.raises(CrossrefError, match="Could not connect"):
        asyncio.run(lookup_doi("10.1234/example"))


def test_invalid_response(monkeypatch):
    original_client = httpx.AsyncClient

    def mock_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"unexpected": "data"})
        )
        return original_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)

    with pytest.raises(CrossrefError, match="Invalid Crossref response"):
        asyncio.run(lookup_doi("10.1234/example"))

