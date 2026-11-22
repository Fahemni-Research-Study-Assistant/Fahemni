
import asyncio
import socket

import httpx
import pytest

from app.services import fulltext


PDF_URL = "https://example.org/paper.pdf"


def mock_client(monkeypatch, handler):
    original_client = httpx.AsyncClient

    def create_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return original_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", create_client)


@pytest.fixture(autouse=True)
def mock_dns(monkeypatch):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("93.184.216.34", port),
            )
        ]

    monkeypatch.setattr(fulltext.socket, "getaddrinfo", fake_getaddrinfo)


def test_accessible_pdf(monkeypatch):
    def handler(request):
        assert request.method == "HEAD"
        return httpx.Response(
            200,
            headers={"Content-Type": "application/pdf"},
        )

    mock_client(monkeypatch, handler)

    result = asyncio.run(fulltext.check_fulltext(PDF_URL))

    assert result == {
        "status": "accessible",
        "url": PDF_URL,
    }


@pytest.mark.parametrize(
    "status_code",
    [401, 403],
)
def test_restricted_pdf(monkeypatch, status_code):
    mock_client(
        monkeypatch,
        lambda request: httpx.Response(status_code),
    )

    result = asyncio.run(fulltext.check_fulltext(PDF_URL))

    assert result["status"] == "restricted"


@pytest.mark.parametrize(
    "status_code",
    [404, 410],
)
def test_unavailable_pdf(monkeypatch, status_code):
    mock_client(
        monkeypatch,
        lambda request: httpx.Response(status_code),
    )

    result = asyncio.run(fulltext.check_fulltext(PDF_URL))

    assert result["status"] == "unavailable"


def test_html_is_not_pdf(monkeypatch):
    mock_client(
        monkeypatch,
        lambda request: httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
        ),
    )

    result = asyncio.run(fulltext.check_fulltext(PDF_URL))

    assert result["status"] == "unknown"


def test_redirect_is_unknown(monkeypatch):
    mock_client(
        monkeypatch,
        lambda request: httpx.Response(
            302,
            headers={"Location": "https://example.org/other.pdf"},
        ),
    )

    result = asyncio.run(fulltext.check_fulltext(PDF_URL))

    assert result["status"] == "unknown"


def test_network_error(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("Connection failed", request=request)

    mock_client(monkeypatch, handler)

    result = asyncio.run(fulltext.check_fulltext(PDF_URL))

    assert result["status"] == "unknown"


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org/paper.pdf",
        "file:///etc/passwd",
        "https://127.0.0.1/paper.pdf",
        "https://192.168.1.1/paper.pdf",
        "https://localhost/paper.pdf",
    ],
)
def test_invalid_or_private_url(url):
    # The mocked DNS response is public, so this also checks
    # whether literal private IPs are properly rejected.
    with pytest.raises(ValueError):
        asyncio.run(fulltext.check_fulltext(url))

