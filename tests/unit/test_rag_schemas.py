
"""Unit tests for Fahemni RAG schemas and prompt construction."""

import importlib.util
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "ai-models"
    / "inference"
    / "rag_schemas.py"
)

spec = importlib.util.spec_from_file_location("rag_schemas", MODULE_PATH)
rag_schemas = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = rag_schemas
spec.loader.exec_module(rag_schemas)


def test_valid_rag_request():
    request = rag_schemas.RAGRequest(
        paper_id="paper_001",
        question="What is retrieval-augmented generation?",
    )

    assert request.paper_id == "paper_001"
    assert request.top_k == 3


@pytest.mark.parametrize("question", ["", "   "])
def test_rejects_blank_question(question):
    with pytest.raises(ValidationError):
        rag_schemas.RAGRequest(
            paper_id="paper_001",
            question=question,
        )


def test_rejects_invalid_top_k():
    with pytest.raises(ValidationError):
        rag_schemas.RAGRequest(
            paper_id="paper_001",
            question="Explain RAG.",
            top_k=0,
        )


def test_rejects_extra_request_fields():
    with pytest.raises(ValidationError):
        rag_schemas.RAGRequest(
            paper_id="paper_001",
            question="Explain RAG.",
            unknown_field="unexpected",
        )


def test_valid_retrieved_passage():
    passage = rag_schemas.RetrievedPassage(
        paper_id="paper_001",
        passage_id="p1",
        text="RAG combines retrieval and generation.",
        score=0.84,
    )

    assert passage.score == 0.84
    assert passage.passage_id == "p1"


def test_rejects_invalid_similarity_score():
    with pytest.raises(ValidationError):
        rag_schemas.RetrievedPassage(
            paper_id="paper_001",
            passage_id="p1",
            text="Example passage.",
            score=1.5,
        )


def test_citation_supports_page_number():
    citation = rag_schemas.Citation(
        paper_id="paper_001",
        passage_id="p1",
        page_number=4,
    )

    assert citation.page_number == 4


def test_response_json_serialization():
    response = rag_schemas.RAGResponse(
        paper_id="paper_001",
        question="What is RAG?",
        answer="RAG combines retrieval with generation.",
        citations=[
            rag_schemas.Citation(
                paper_id="paper_001",
                passage_id="p1",
                page_number=2,
            )
        ],
        model_name="qwen2.5:3b",
    )

    serialized = response.model_dump_json()
    restored = rag_schemas.RAGResponse.model_validate_json(serialized)

    assert restored.answer == response.answer
    assert restored.citations[0].page_number == 2


def test_prompt_includes_question_and_source():
    passage = rag_schemas.RetrievedPassage(
        paper_id="paper_001",
        passage_id="p1",
        text="RAG combines retrieval and language generation.",
        score=0.9,
    )

    prompt = rag_schemas.build_grounded_prompt(
        question="What is RAG?",
        passages=[passage],
    )

    assert "What is RAG?" in prompt
    assert "[paper_001:p1]" in prompt
    assert passage.text in prompt
    assert "Do not invent facts or references." in prompt


def test_prompt_rejects_empty_passages():
    with pytest.raises(ValueError, match="At least one passage"):
        rag_schemas.build_grounded_prompt(
            question="What is RAG?",
            passages=[],
        )


def test_prompt_rejects_blank_question():
    passage = rag_schemas.RetrievedPassage(
        paper_id="paper_001",
        passage_id="p1",
        text="Example passage.",
        score=0.8,
    )

    with pytest.raises(ValueError, match="Question cannot be blank"):
        rag_schemas.build_grounded_prompt(
            question="   ",
            passages=[passage],
        )



TEXT_FIELD_CASES = [
    (
        rag_schemas.RAGRequest,
        {
            "paper_id": "paper_001",
            "question": "What is RAG?",
        },
        ("paper_id", "question"),
    ),
    (
        rag_schemas.RetrievedPassage,
        {
            "paper_id": "paper_001",
            "passage_id": "p1",
            "text": "Example passage.",
            "score": 0.9,
        },
        ("paper_id", "passage_id", "text"),
    ),
    (
        rag_schemas.Citation,
        {
            "paper_id": "paper_001",
            "passage_id": "p1",
        },
        ("paper_id", "passage_id"),
    ),
    (
        rag_schemas.RAGResponse,
        {
            "paper_id": "paper_001",
            "question": "What is RAG?",
            "answer": "RAG combines retrieval and generation.",
            "model_name": "qwen2.5:3b",
        },
        ("paper_id", "question", "answer", "model_name"),
    ),
]


@pytest.mark.parametrize("schema,payload,fields", TEXT_FIELD_CASES)
@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_required_text_fields_reject_blank_values(
    schema, payload, fields, blank
):
    for field in fields:
        invalid_payload = {**payload, field: blank}

        with pytest.raises(ValidationError) as exc_info:
            schema(**invalid_payload)

        assert any(
            error["loc"] == (field,)
            for error in exc_info.value.errors()
        )


@pytest.mark.parametrize("schema,payload,fields", TEXT_FIELD_CASES)
def test_required_text_fields_strip_whitespace(
    schema, payload, fields
):
    padded_payload = {
        **payload,
        **{
            field: f"  {payload[field]}  "
            for field in fields
        },
    }

    result = schema(**padded_payload)

    for field in fields:
        assert getattr(result, field) == payload[field]


@pytest.mark.parametrize(
    "raw_score,expected",
    [
        (1.000000238418579, 1.0),
        (-1.000000238418579, -1.0),
        (1.0, 1.0),
        (-1.0, -1.0),
        (0.84, 0.84),
        (0.0, 0.0),
    ],
)
def test_similarity_score_rounding(raw_score, expected):
    passage = rag_schemas.RetrievedPassage(
        paper_id="paper_001",
        passage_id="p1",
        text="Example passage.",
        score=raw_score,
    )

    assert passage.score == expected


@pytest.mark.parametrize(
    "score",
    [
        1.0001,
        -1.0001,
        1.5,
        -1.5,
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_rejects_genuinely_invalid_similarity_scores(score):
    with pytest.raises(ValidationError):
        rag_schemas.RetrievedPassage(
            paper_id="paper_001",
            passage_id="p1",
            text="Example passage.",
            score=score,
        )

