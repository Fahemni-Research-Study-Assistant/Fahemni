
import hashlib

import pytest

from app.services.duplicates import (
    normalize_doi,
    normalize_arxiv_id,
    pdf_sha256,
    is_duplicate,
)


@pytest.mark.parametrize(
    "doi",
    [
        "10.1234/EXAMPLE",
        "DOI:10.1234/example",
        "https://doi.org/10.1234/example",
        "https://dx.doi.org/10.1234/example",
        "10.1234%2Fexample",
    ],
)
def test_normalize_doi(doi):
    assert normalize_doi(doi) == "10.1234/example"


@pytest.mark.parametrize(
    "doi",
    ["", "invalid", "1234/example"],
)
def test_invalid_doi(doi):
    with pytest.raises(ValueError, match="Invalid DOI"):
        normalize_doi(doi)


@pytest.mark.parametrize(
    "arxiv_id",
    [
        "1706.03762",
        "1706.03762v2",
        "https://arxiv.org/abs/1706.03762",
        "https://arxiv.org/pdf/1706.03762.pdf",
    ],
)
def test_normalize_arxiv_id(arxiv_id):
    assert normalize_arxiv_id(arxiv_id) == "1706.03762"


@pytest.mark.parametrize(
    "arxiv_id",
    ["", "invalid", "1706.abcde"],
)
def test_invalid_arxiv_id(arxiv_id):
    with pytest.raises(ValueError, match="Invalid arXiv ID"):
        normalize_arxiv_id(arxiv_id)


def test_pdf_sha256():
    data = b"%PDF-1.4\nexample content"

    assert pdf_sha256(data) == hashlib.sha256(data).hexdigest()


def test_identical_pdf_hashes():
    pdf = b"%PDF-1.4\nsame paper"

    assert pdf_sha256(pdf) == pdf_sha256(pdf)


def test_different_pdf_hashes():
    first = b"%PDF-1.4\nfirst paper"
    second = b"%PDF-1.4\nsecond paper"

    assert pdf_sha256(first) != pdf_sha256(second)


def test_pdf_sha256_requires_bytes():
    with pytest.raises(TypeError):
        pdf_sha256("not bytes")


def test_duplicate_by_doi():
    existing = [{"doi": "https://doi.org/10.1234/example"}]
    candidate = {"doi": "10.1234/EXAMPLE"}

    assert is_duplicate(candidate, existing)


def test_duplicate_by_arxiv_id():
    existing = [{"arxiv_id": "1706.03762v1"}]
    candidate = {"arxiv_id": "1706.03762v3"}

    assert is_duplicate(candidate, existing)


def test_duplicate_by_pdf_hash():
    content = b"%PDF-1.4\nexample"
    digest = pdf_sha256(content)

    existing = [{"sha256": digest}]
    candidate = {"sha256": digest}

    assert is_duplicate(candidate, existing)


def test_not_duplicate():
    existing = [
        {
            "doi": "10.1234/first",
            "arxiv_id": "1706.03762",
            "sha256": "abc123",
        }
    ]

    candidate = {
        "doi": "10.1234/second",
        "arxiv_id": "2301.00001",
        "sha256": "def456",
    }

    assert not is_duplicate(candidate, existing)


def test_empty_collection():
    assert not is_duplicate(
        {"doi": "10.1234/example"},
        [],
    )

