
"""Tests for Fahemni's Week 2 educational features."""

import sys
from pathlib import Path

import pytest

INFERENCE_DIR = (
    Path(__file__).resolve().parents[2]
    / "ai-models"
    / "inference"
)
sys.path.insert(0, str(INFERENCE_DIR))

from app.rag.rag_schemas import RetrievedPassage
from app.rag.study_features import StudyFeatureService


@pytest.fixture
def passages():
    return [
        RetrievedPassage(
            paper_id="paper_001",
            passage_id="p1",
            text=(
                "RAG combines information retrieval "
                "with language model generation."
            ),
            score=0.9,
        ),
        RetrievedPassage(
            paper_id="paper_001",
            passage_id="p2",
            text=(
                "Dense retrieval represents passages "
                "as numerical vectors."
            ),
            score=0.8,
        ),
    ]


@pytest.fixture
def service():
    return StudyFeatureService(
        generate=lambda prompt: (
            "RAG combines retrieval and generation. "
            "[paper_001:p1]"
        )
    )


def test_section_summary(service, passages):
    result = service.summarize_section(
        "Introduction", passages
    )

    assert result["section_title"] == "Introduction"
    assert result["paper_id"] == "paper_001"
    assert len(result["citations"]) == 1
    assert result["citations"][0].passage_id == "p1"


def test_full_paper_summary(service, passages):
    result = service.summarize_paper(passages)

    assert result["passage_count"] == 2
    assert result["paper_id"] == "paper_001"
    assert len(result["citations"]) == 1


def test_jargon_explanation(service, passages):
    result = service.explain_jargon(
        "Dense retrieval", passages
    )

    assert result["term"] == "Dense retrieval"
    assert result["paper_id"] == "paper_001"
    assert len(result["citations"]) == 1


def test_rejects_empty_section_title(service, passages):
    with pytest.raises(ValueError, match="Section title"):
        service.summarize_section("  ", passages)


def test_rejects_empty_jargon_term(service, passages):
    with pytest.raises(ValueError, match="Term"):
        service.explain_jargon("  ", passages)


def test_rejects_empty_passages(service):
    with pytest.raises(ValueError, match="At least one passage"):
        service.summarize_paper([])


def test_rejects_passages_from_multiple_papers(service, passages):
    other = RetrievedPassage(
        paper_id="paper_002",
        passage_id="p1",
        text="Other paper content.",
        score=0.7,
    )

    with pytest.raises(ValueError, match="one paper"):
        service.summarize_paper([passages[0], other])


def test_rejects_missing_citations(passages):
    service = StudyFeatureService(
        generate=lambda prompt: "This is a summary without references."
    )

    with pytest.raises(ValueError, match="no supporting citations"):
        service.summarize_paper(passages)


def test_rejects_fabricated_citations(passages):
    service = StudyFeatureService(
        generate=lambda prompt: "Unsupported claim [paper_001:p99]."
    )

    with pytest.raises(ValueError, match="unsupported citation"):
        service.summarize_paper(passages)


def test_rejects_empty_model_response(passages):
    service = StudyFeatureService(generate=lambda prompt: "  ")

    with pytest.raises(RuntimeError, match="empty response"):
        service.summarize_paper(passages)


def test_background_labeling(passages):
    categories = iter(["background", "methodology"])

    service = StudyFeatureService(
        generate=lambda prompt: next(categories)
    )

    results = service.label_background(passages)

    assert results == [
        {
            "paper_id": "paper_001",
            "passage_id": "p1",
            "label": "background",
        },
        {
            "paper_id": "paper_001",
            "passage_id": "p2",
            "label": "methodology",
        },
    ]


def test_rejects_invalid_background_label(passages):
    service = StudyFeatureService(
        generate=lambda prompt: "something else"
    )

    with pytest.raises(ValueError, match="Invalid academic category"):
        service.label_background(passages)


def test_background_labeling_empty_passages(service):
    with pytest.raises(ValueError, match="At least one passage"):
        service.label_background([])
