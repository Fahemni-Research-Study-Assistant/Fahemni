
import asyncio

import httpx
import pytest

from app.services.arxiv import ArxivError, lookup_arxiv


VALID_RESPONSE = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
    <entry>
        <id>http://arxiv.org/abs/1706.03762</id>
        <title>Attention Is All You Need</title>
        <published>2017-06-12T17:57:34Z</published>
        <summary>A paper about the Transformer architecture.</summary>
        <author><name>Ashish Vaswani</name></author>
        <author><name>Noam Shazeer</name></author>
        <link
            title="pdf"
            href="https://arxiv.org/pdf/1706.03762"
            type="application/pdf"
        />
    </entry>
</feed>
"""

EMPTY_RESPONSE = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"></feed>
"""


def mock_client(monkeypatch, handler):
    original_client = httpx.AsyncClient

    def create_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return original_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", create_client)


def test_lookup_arxiv(monkeypatch):
    def handler(request):
        assert request.url.params["id_list"] == "1706.03762"
        return httpx.Response(200, text=VALID_RESPONSE)

    mock_client(monkeypatch, handler)

    result = asyncio.run(lookup_arxiv("1706.03762"))

    assert result["arxiv_id"] == "1706.03762"
    assert result["title"] == "Attention Is All You Need"
    assert result["authors"] == ["Ashish Vaswani", "Noam Shazeer"]
    assert result["publication_date"] == "2017-06-12T17:57:34Z"
    assert result["abstract"] == "A paper about the Transformer architecture."
    assert result["pdf_url"] == "https://arxiv.org/pdf/1706.03762"


@pytest.mark.parametrize(
    "arxiv_id",
    ["", "invalid", "123456", "1706.abcde", "https://example.com"],
)
def test_invalid_arxiv_id(arxiv_id):
    with pytest.raises(ValueError, match="Invalid arXiv ID"):
        asyncio.run(lookup_arxiv(arxiv_id))


def test_missing_paper(monkeypatch):
    mock_client(
        monkeypatch,
        lambda request: httpx.Response(200, text=EMPTY_RESPONSE),
    )

    with pytest.raises(ArxivError, match="Paper not found"):
        asyncio.run(lookup_arxiv("1706.03762"))


def test_http_error(monkeypatch):
    mock_client(
        monkeypatch,
        lambda request: httpx.Response(503, text="Service unavailable"),
    )

    with pytest.raises(ArxivError, match="arXiv request failed"):
        asyncio.run(lookup_arxiv("1706.03762"))


def test_network_error(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("Connection failed", request=request)

    mock_client(monkeypatch, handler)

    with pytest.raises(ArxivError, match="Could not connect"):
        asyncio.run(lookup_arxiv("1706.03762"))


def test_invalid_xml(monkeypatch):
    mock_client(
        monkeypatch,
        lambda request: httpx.Response(200, text="<invalid"),
    )

    with pytest.raises(ArxivError, match="Invalid arXiv response"):
        asyncio.run(lookup_arxiv("1706.03762"))

def test_mismatched_arxiv_id(monkeypatch):
    mismatched_response = VALID_RESPONSE.replace(
        "1706.03762",
        "2301.00001",
    )

    mock_client(
        monkeypatch,
        lambda request: httpx.Response(
            200,
            text=mismatched_response,
        ),
    )

    with pytest.raises(
        ArxivError,
        match="Returned paper ID does not match",
    ):
        asyncio.run(lookup_arxiv("1706.03762"))



def test_legacy_identity(monkeypatch):
    response = VALID_RESPONSE.replace("1706.03762", "hep-th/9901001")
    mock_client(monkeypatch, lambda request: httpx.Response(200, text=response))
    result = asyncio.run(lookup_arxiv("hep-th/9901001v2"))
    assert result["arxiv_id"] == "hep-th/9901001v2"
