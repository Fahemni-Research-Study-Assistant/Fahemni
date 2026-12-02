"""Tests for structured study-feature generation."""

from unittest.mock import Mock

import pytest
from app.llm.ollama import LLMError, LLMUnavailableError
from app.rag.generation import (
    GroundedClaim,
    GroundedResponse,
    StructuredRAGGenerator,
)
from app.rag.rag_schemas import RetrievedPassage
from app.rag.study_features import (
    INSUFFICIENT_STUDY_EVIDENCE,
    StudyFeatureService,
)


@pytest.fixture
def passages():
    return [
        RetrievedPassage(
            paper_id="paper_001",
            passage_id="p1",
            text="RAG combines retrieval and generation.",
            score=0.9,
            page_number=1,
            source_id="paper_001:p1",
            section_title="Introduction",
            start_offset=0,
            end_offset=38,
        ),
        RetrievedPassage(
            paper_id="paper_001",
            passage_id="p2",
            text="FAISS retrieves similar vectors.",
            score=0.8,
            page_number=2,
            source_id="paper_001:p2",
            section_title="Methodology",
            start_offset=0,
            end_offset=32,
        ),
    ]


def test_structured_source_resolution(passages):
    generate = Mock()

    structured = Mock(
        return_value=GroundedResponse(
            insufficient_evidence=False,
            claims=[
                GroundedClaim(
                    text="FAISS retrieves similar vectors.",
                    source_ids=["S2"],
                )
            ],
        )
    )

    service = StudyFeatureService(
        generate=generate,
        structured_generate=structured,
    )

    result = service.explain_jargon("FAISS", passages)

    assert "[paper_001:p2]" in result["content"]

    citation = result["citations"][0]

    assert citation.paper_id == "paper_001"
    assert citation.passage_id == "p2"
    assert citation.page_number == 2
    assert citation.source_id == "paper_001:p2"
    assert citation.section_title == "Methodology"
    assert citation.start_offset == 0
    assert citation.end_offset == 32

    generate.assert_not_called()


def test_unknown_source_rejected(passages):
    structured = Mock(
        return_value=GroundedResponse(
            insufficient_evidence=False,
            claims=[
                GroundedClaim(
                    text="Unsupported claim.",
                    source_ids=["S99"],
                )
            ],
        )
    )

    service = StudyFeatureService(
        generate=Mock(),
        structured_generate=structured,
    )

    result = service.explain_jargon("FAISS", passages)
    assert structured.call_count == 2
    assert "Unsupported claim" not in result["content"]
    assert result["citations"][0].passage_id == "p2"
    assert "Extractive paper evidence" in result["content"]


def test_structured_insufficient_evidence(passages):
    structured = Mock(
        return_value=GroundedResponse(
            insufficient_evidence=True,
            claims=[],
        )
    )

    service = StudyFeatureService(
        generate=Mock(),
        structured_generate=structured,
    )

    result = service.explain_jargon(
        "Unknown term",
        passages,
    )

    assert result["content"] == INSUFFICIENT_STUDY_EVIDENCE
    assert result["citations"] == []


def test_multiple_claims_resolve_sources(passages):
    structured = Mock(
        return_value=GroundedResponse(
            insufficient_evidence=False,
            claims=[
                GroundedClaim(
                    text="RAG combines retrieval and generation.",
                    source_ids=["S1"],
                ),
                GroundedClaim(
                    text="FAISS retrieves similar vectors.",
                    source_ids=["S2"],
                ),
            ],
        )
    )

    service = StudyFeatureService(
        generate=Mock(),
        structured_generate=structured,
    )

    result = service.summarize_paper(passages)

    assert len(result["citations"]) == 2

    assert {
        citation.passage_id
        for citation in result["citations"]
    } == {"p1", "p2"}


def test_structured_generator_restricts_schema():
    client = Mock()

    client.chat_json.return_value = {
        "claims": [
            {
                "text": "FAISS retrieves vectors.",
                "source_ids": ["S1"],
            }
        ],
    }

    generator = StructuredRAGGenerator(client)

    result = generator("Explain FAISS.", ["S1", "S2"])

    schema = client.chat_json.call_args.kwargs["schema"]

    allowed = schema["$defs"]["GroundedClaim"][
        "properties"
    ]["source_ids"]["items"]["enum"]

    assert allowed == ["S1", "S2"]
    assert result.claims[0].source_ids == ["S1"]


@pytest.mark.parametrize(
    "response",
    [
        {
            "insufficient_evidence": False,
            "claims": [],
        },
        {
            "insufficient_evidence": True,
            "claims": [
                {
                    "text": "Unexpected claim.",
                    "source_ids": ["S1"],
                }
            ],
        },
    ],
)
def test_obsolete_wire_state_rejected(response):
    client = Mock()
    client.chat_json.return_value = response

    generator = StructuredRAGGenerator(client)

    with pytest.raises(ValueError):
        generator("Explain FAISS.", ["S1"])

@pytest.mark.parametrize("reply", [{"claims": []}, {"claims": [{"text": "x", "source_ids": []}]}])
def test_summary_recovers_from_invalid_or_empty_claims(passages, reply):
    client = Mock()
    client.chat_json.return_value = reply
    service = StudyFeatureService(Mock(), StructuredRAGGenerator(client))
    result = service.summarize_paper(passages)
    assert client.chat_json.call_count == 2
    assert "Extractive paper evidence" in result["content"]
    assert len(result["citations"]) == 2
    for passage in passages:
        assert passage.text in result["content"]


def test_single_source_retry_recovers(passages):
    client = Mock()
    client.chat_json.side_effect = [LLMError("invalid JSON"), {
        "claims": [{"text": passages[0].text, "source_ids": ["S1"]}]
    }]
    service = StudyFeatureService(Mock(), StructuredRAGGenerator(client))
    result = service.summarize_section("Introduction", passages[:1])
    assert client.chat_json.call_count == 2
    assert result["citations"][0].passage_id == "p1"
    assert "Extractive paper evidence" not in result["content"]


def test_unavailable_model_is_not_hidden(passages):
    structured = Mock(side_effect=LLMUnavailableError("offline"))
    service = StudyFeatureService(Mock(), structured)
    with pytest.raises(LLMUnavailableError):
        service.summarize_paper(passages)
    assert structured.call_count == 1


def test_background_paper_evidence_is_verbatim(passages):
    structured = Mock()
    service = StudyFeatureService(Mock(return_value="FAISS is a search library."), structured)
    result = service.explain_background("FAISS", passages)
    assert passages[1].text in result["paper_evidence"]["content"]
    assert "library" not in result["paper_evidence"]["content"]
    assert result["general_background"]["citations"] == []
    structured.assert_not_called()


def test_empty_claims_is_valid_abstention():
    client = Mock()
    client.chat_json.return_value = {"claims": []}
    result = StructuredRAGGenerator(client)("Unknown term", ["S1"])
    assert result.insufficient_evidence
    assert not result.claims


def test_unknown_wire_source_rejected():
    client = Mock()
    client.chat_json.return_value = {"claims": [{"text": "x", "source_ids": ["S99"]}]}
    with pytest.raises(ValueError, match="unknown source"):
        StructuredRAGGenerator(client)("Explain", ["S1"])



def test_background_retries_invalid_general_response(passages):
    generate = Mock(side_effect=[LLMError("invalid JSON"), "FAISS is a search library."])
    service = StudyFeatureService(generate, Mock())
    result = service.explain_background("FAISS", passages)
    assert generate.call_count == 2
    assert result["general_background"]["content"] == "FAISS is a search library."


def test_summary_missing_passage_uses_extractive_fallback(passages):
    structured = Mock(return_value=GroundedResponse(
        insufficient_evidence=False,
        claims=[GroundedClaim(text=passages[0].text, source_ids=["S1"])],
    ))
    result = StudyFeatureService(Mock(), structured).summarize_paper(passages)
    assert structured.call_count == 2
    assert len(result["citations"]) == 2
    assert "Extractive paper evidence" in result["content"]
