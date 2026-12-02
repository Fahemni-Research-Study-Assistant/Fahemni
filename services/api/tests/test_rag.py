"""API contract tests for grounded study features."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from app.llm.ollama import LLMUnavailableError
from app.main import app
from app.rag.citation_validator import CitationValidationError
from app.routers.rag import get_pipeline
from fastapi.testclient import TestClient

PAPER_ID = "550e8400-e29b-41d4-a716-446655440000"
BASE_URL = f"/papers/{PAPER_ID}"

CITATION = {
    "paper_id": PAPER_ID,
    "passage_id": "passage-1-c1",
    "page_number": 1,
    "source_id": f"{PAPER_ID}:p1",
    "section_title": "Methodology",
    "start_offset": 0,
    "end_offset": 50,
}


@pytest.fixture
def pipeline():
    service = Mock()

    service.passages = [
        SimpleNamespace(section_title="Methodology"),
    ]

    service.ask.return_value = {
        "paper_id": PAPER_ID,
        "question": "What is retrieval?",
        "answer": (
            f"Retrieval finds information "
            f"[{PAPER_ID}:passage-1-c1]."
        ),
        "citations": [CITATION],
        "model_name": "qwen2.5:3b",
    }

    service.summarize_paper.return_value = {
        "paper_id": PAPER_ID,
        "content": "Paper summary.",
        "citations": [CITATION],
        "passage_count": 3,
        "batch_count": 1,
        "model_name": "qwen2.5:3b",
    }

    service.summarize_section.return_value = {
        **service.summarize_paper.return_value,
        "section_title": "Methodology",
    }

    service.explain_jargon.return_value = {
        "paper_id": PAPER_ID,
        "term": "Retrieval",
        "content": "Retrieval finds relevant information.",
        "citations": [CITATION],
    }

    service.explain_background.return_value = {
        "paper_id": PAPER_ID,
        "term": "Retrieval",
        "paper_evidence": {
            "label": "paper_evidence",
            "content": "The paper uses retrieval.",
            "citations": [CITATION],
        },
        "general_background": {
            "label": "general_background",
            "content": "Retrieval finds relevant information.",
            "citations": [],
        },
    }

    return service


@pytest.fixture
def rag_client(pipeline):
    app.dependency_overrides[get_pipeline] = lambda: pipeline

    try:
        with TestClient(app) as client:
            yield client

    finally:
        app.dependency_overrides.pop(get_pipeline, None)


def test_ask(rag_client, pipeline):
    response = rag_client.post(
        f"{BASE_URL}/ask",
        json={
            "question": "What is retrieval?",
            "top_k": 3,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["paper_id"] == PAPER_ID
    assert data["citations"][0] == CITATION

    pipeline.ask.assert_called_once_with(
        "What is retrieval?",
        3,
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"question": "   "},
        {"question": "Retrieval?", "top_k": 0},
        {"question": "Retrieval?", "top_k": 21},
        {"question": "Retrieval?", "unexpected": True},
    ],
)
def test_invalid_request(rag_client, payload):
    response = rag_client.post(
        f"{BASE_URL}/ask",
        json=payload,
    )

    assert response.status_code == 422


def test_full_summary(rag_client, pipeline):
    response = rag_client.post(f"{BASE_URL}/summary")

    assert response.status_code == 200
    assert response.json()["passage_count"] == 3

    pipeline.summarize_paper.assert_called_once_with()


def test_section_summary(rag_client, pipeline):
    response = rag_client.post(
        f"{BASE_URL}/section-summary",
        json={"section_title": "Methodology"},
    )

    assert response.status_code == 200

    pipeline.summarize_section.assert_called_once_with(
        "Methodology",
    )


def test_unknown_section(rag_client):
    response = rag_client.post(
        f"{BASE_URL}/section-summary",
        json={"section_title": "Unknown"},
    )

    assert response.status_code == 404


def test_jargon(rag_client, pipeline):
    response = rag_client.post(
        f"{BASE_URL}/jargon/explain",
        json={"term": "Retrieval"},
    )

    assert response.status_code == 200
    assert response.json()["term"] == "Retrieval"

    pipeline.explain_jargon.assert_called_once_with(
        "Retrieval",
        3,
    )


def test_background(rag_client):
    response = rag_client.post(
        f"{BASE_URL}/background",
        json={"term": "Retrieval"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["paper_evidence"]["label"] == "paper_evidence"

    assert data["paper_evidence"]["citations"] == [CITATION]

    assert (
        data["general_background"]["label"]
        == "general_background"
    )

    assert data["general_background"]["citations"] == []


def test_model_unavailable(rag_client, pipeline):
    pipeline.ask.side_effect = LLMUnavailableError(
        "Ollama unavailable."
    )

    response = rag_client.post(
        f"{BASE_URL}/ask",
        json={"question": "Retrieval?"},
    )

    assert response.status_code == 503


def test_invalid_citation(rag_client, pipeline):
    pipeline.ask.side_effect = CitationValidationError(
        "Unsupported citation."
    )

    response = rag_client.post(
        f"{BASE_URL}/ask",
        json={"question": "Retrieval?"},
    )

    assert response.status_code == 502


def test_openapi_contains_rag_endpoints(rag_client):
    response = rag_client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    for endpoint in (
        "ask",
        "summary",
        "section-summary",
        "jargon/explain",
        "background",
    ):
        assert f"/papers/{{paper_id}}/{endpoint}" in paths