
"""Tests for Fahemni citation validation."""

import sys
from pathlib import Path

import pytest

INFERENCE_DIR = (
    Path(__file__).resolve().parents[2]
    / "ai-models"
    / "inference"
)
sys.path.insert(0, str(INFERENCE_DIR))

from app.rag.citation_validator import (
    CitationValidationError,
    validate_citations,
)
from app.rag.rag_schemas import Citation, RetrievedPassage


@pytest.fixture
def passages():
    return [
        RetrievedPassage(
            paper_id="paper_001",
            passage_id="p1",
            text="RAG combines retrieval and generation.",
            score=0.9,
        ),
        RetrievedPassage(
            paper_id="paper_001",
            passage_id="p2",
            text="Dense retrieval uses embeddings.",
            score=0.8,
        ),
    ]


def test_valid_citations_are_accepted(passages):
    citations = [
        Citation(paper_id="paper_001", passage_id="p1"),
        Citation(paper_id="paper_001", passage_id="p2"),
    ]

    result = validate_citations(
        citations, passages, "paper_001"
    )

    assert len(result) == 2
    assert result[0].passage_id == "p1"


def test_rejects_fabricated_passage(passages):
    citations = [
        Citation(paper_id="paper_001", passage_id="p99")
    ]

    with pytest.raises(CitationValidationError, match="Unsupported"):
        validate_citations(citations, passages, "paper_001")


def test_rejects_wrong_paper(passages):
    citations = [
        Citation(paper_id="paper_002", passage_id="p1")
    ]

    with pytest.raises(CitationValidationError, match="different paper"):
        validate_citations(citations, passages, "paper_001")


def test_rejects_empty_passages():
    citations = [
        Citation(paper_id="paper_001", passage_id="p1")
    ]

    with pytest.raises(CitationValidationError, match="without retrieved"):
        validate_citations(citations, [], "paper_001")


def test_rejects_blank_paper_id(passages):
    with pytest.raises(CitationValidationError, match="blank"):
        validate_citations([], passages, "  ")


def test_rejects_duplicate_citations(passages):
    citations = [
        Citation(paper_id="paper_001", passage_id="p1"),
        Citation(paper_id="paper_001", passage_id="p1"),
    ]

    with pytest.raises(CitationValidationError, match="Duplicate"):
        validate_citations(citations, passages, "paper_001")


def test_allows_empty_citation_list(passages):
    result = validate_citations([], passages, "paper_001")

    assert result == []
