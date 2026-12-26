"""Tests for the unified Fahemni RAG pipeline."""

from dataclasses import asdict
from unittest.mock import Mock

import pytest
from app.rag.citation_validator import CitationValidationError
from app.rag.passage_preparation import prepare_passages
from app.rag.pipeline import INSUFFICIENT_EVIDENCE, RAGPipeline


@pytest.fixture
def paper():
    return {
        "paper_id": "paper_001",
        "passages": [
            {
                "passage_id": "p1",
                "page_number": 1,
                "source_id": "paper_001:p1",
                "text": (
                    "1 Introduction\n"
                    "Retrieval grounds generated answers.\n"
                    "2 Methodology\n"
                    "Dense retrieval uses embeddings."
                ),
            },
            {
                "passage_id": "p2",
                "page_number": 2,
                "source_id": "paper_001:p2",
                "text": "FAISS searches normalized vectors.",
            },
        ],
    }


@pytest.fixture
def pipeline(paper):
    retriever = Mock()
    generate = Mock()

    service = RAGPipeline(
        generate=generate,
        model_name="qwen2.5:3b",
        retriever=retriever,
    )

    service.load_paper(paper)

    retriever.search.return_value = [
        {
            **asdict(service.passages[0]),
            "score": 0.85,
        }
    ]

    return service


def test_section_boundaries(paper):
    passages = prepare_passages(paper)

    assert passages[0].section_title == "Introduction"
    assert passages[1].section_title == "Methodology"
    assert passages[2].section_title == "Methodology"


def test_source_offsets(paper):
    passages = prepare_passages(paper)

    for passage in passages:
        source = paper["passages"][passage.page_number - 1]

        assert source["text"][
            passage.start_offset:passage.end_offset
        ] == passage.text


def test_retrieval(pipeline):
    results = pipeline.retrieve("What is retrieval?")

    assert len(results) == 1
    assert results[0].paper_id == "paper_001"

    pipeline.retriever.search.assert_called_once_with(
        "What is retrieval?",
        top_k=3,
        paper_id="paper_001",
    )


def test_grounded_answer(pipeline):
    pipeline.generate.return_value = (
        "Retrieval grounds answers [paper_001:p1-c1]."
    )

    result = pipeline.ask("What is retrieval?")

    assert result.paper_id == "paper_001"
    assert result.model_name == "qwen2.5:3b"
    assert len(result.citations) == 1
    assert result.citations[0].page_number == 1
    assert result.citations[0].source_id == "paper_001:p1"
    assert result.citations[0].section_title == "Introduction"


def test_fabricated_citation(pipeline):
    pipeline.generate.return_value = (
        "Unsupported claim [paper_001:fake]."
    )

    with pytest.raises(CitationValidationError):
        pipeline.ask("What is retrieval?")


def test_missing_citation(pipeline):
    pipeline.generate.return_value = "An unsupported answer."

    result = pipeline.ask("What is retrieval?")

    assert result.answer == INSUFFICIENT_EVIDENCE
    assert result.citations == []


def test_no_retrieval_results(pipeline):
    pipeline.retriever.search.return_value = []

    result = pipeline.ask("What is retrieval?")

    assert result.answer == INSUFFICIENT_EVIDENCE
    pipeline.generate.assert_not_called()


def test_explicit_insufficient_evidence(pipeline):
    pipeline.generate.return_value = INSUFFICIENT_EVIDENCE

    result = pipeline.ask("What is retrieval?")

    assert result.citations == []


def test_section_summary(pipeline):
    pipeline.generate.return_value = (
        "Retrieval grounds answers [paper_001:p1-c1]."
    )

    result = pipeline.summarize_section("Introduction")

    assert result["section_title"] == "Introduction"
    assert result["passage_count"] == 1
    assert len(result["citations"]) == 1


def test_missing_section(pipeline):
    with pytest.raises(ValueError, match="Section not found"):
        pipeline.summarize_section("Unknown")


def test_full_paper_summary(pipeline):
    pipeline.generate.side_effect = [
        "Retrieval grounds answers [paper_001:p1-c1].",
        (
            "Dense retrieval uses embeddings [paper_001:p1-c2]. "
            "FAISS searches vectors [paper_001:p2-c1]."
        ),
    ]

    result = pipeline.summarize_paper()

    assert result["passage_count"] == 3
    assert result["batch_count"] == 2
    assert len(result["citations"]) == 3

    assert {
        citation.passage_id
        for citation in result["citations"]
    } == {
        "p1-c1",
        "p1-c2",
        "p2-c1",
    }

    assert pipeline.generate.call_count == 2


def test_jargon(pipeline):
    pipeline.generate.return_value = (
        "Retrieval grounds answers [paper_001:p1-c1]."
    )

    result = pipeline.explain_jargon("Retrieval")

    assert result["term"] == "Retrieval"
    assert len(result["citations"]) == 1


def test_background_provenance(pipeline):
    pipeline.generate.side_effect = [
        "Retrieval grounds answers [paper_001:p1-c1].",
        "Retrieval is the process of finding relevant information.",
    ]

    result = pipeline.explain_background("Retrieval")

    assert result["paper_evidence"]["label"] == "paper_evidence"
    assert len(result["paper_evidence"]["citations"]) == 1

    assert (
        result["general_background"]["label"]
        == "general_background"
    )
    assert result["general_background"]["citations"] == []


def test_unloaded_paper():
    service = RAGPipeline(
        generate=Mock(),
        model_name="qwen2.5:3b",
        retriever=Mock(),
    )

    with pytest.raises(RuntimeError, match="Load a paper"):
        service.ask("What is retrieval?")

def test_multiple_summary_batches(pipeline):
    pipeline.max_context_chars = max(
        len(p.text)
        + len(p.paper_id)
        + len(p.passage_id)
        + 10
        for p in pipeline.passages
    )

    pipeline.generate.side_effect = [
        "Introduction [paper_001:p1-c1].",
        "Methodology [paper_001:p1-c2].",
        "Vector search [paper_001:p2-c1].",
    ]

    result = pipeline.summarize_paper()

    assert result["batch_count"] == 3
    assert result["passage_count"] == 3
    assert len(result["citations"]) == 3


def test_incorrect_citation_offset(pipeline):
    from app.rag.citation_validator import validate_citations
    from app.rag.rag_schemas import Citation

    passages = pipeline.retrieve("Retrieval")

    citation = Citation(
        paper_id="paper_001",
        passage_id="p1-c1",
        start_offset=999,
    )

    with pytest.raises(
        CitationValidationError,
        match="Incorrect start offset",
    ):
        validate_citations(
            [citation],
            passages,
            "paper_001",
        )


def test_jargon_insufficient_evidence(pipeline):
    from app.rag.study_features import (
        INSUFFICIENT_STUDY_EVIDENCE,
    )

    pipeline.generate.return_value = (
        INSUFFICIENT_STUDY_EVIDENCE
    )

    result = pipeline.explain_jargon(
        "Unknown terminology",
    )

    assert result["content"] == INSUFFICIENT_STUDY_EVIDENCE
    assert result["citations"] == []

def test_prompt_contains_only_real_citation_identifiers(pipeline):
    from app.rag.rag_schemas import build_grounded_prompt
    from app.rag.study_features import CITATION_PATTERN

    passages = pipeline.retrieve("Retrieval")

    prompt = build_grounded_prompt(
        "What is retrieval?",
        passages,
    )

    allowed = {
        (passage.paper_id, passage.passage_id)
        for passage in passages
    }

    references = set(CITATION_PATTERN.findall(prompt))

    assert references == allowed
    assert "[example:p1]" not in prompt
    assert "120 participants" not in prompt


def test_rejects_foreign_example_citation(pipeline):
    pipeline.generate.return_value = (
        "The study included 120 participants [example:p1]."
    )

    with pytest.raises(
        CitationValidationError,
        match="different paper",
    ):
        pipeline.ask("What accuracy was reported?")

def test_full_summary_uses_section_specific_prompts(pipeline):
    pipeline.generate.side_effect = [
        "Retrieval grounds answers [paper_001:p1-c1].",
        (
            "Dense retrieval uses embeddings [paper_001:p1-c2]. "
            "FAISS searches vectors [paper_001:p2-c1]."
        ),
    ]

    result = pipeline.summarize_paper()

    prompts = [
        call.args[0]
        for call in pipeline.generate.call_args_list
    ]

    assert result["batch_count"] == 2
    assert "Introduction" in prompts[0]
    assert "Methodology" in prompts[1]
    assert "Do not summarize the entire paper" in prompts[0]
    assert "Do not summarize the entire paper" in prompts[1]


def test_full_summary_rejects_uncited_batch(pipeline):
    from app.rag.study_features import (
        INSUFFICIENT_STUDY_EVIDENCE,
    )

    pipeline.generate.side_effect = [
        "Retrieval grounds answers [paper_001:p1-c1].",
        INSUFFICIENT_STUDY_EVIDENCE,
    ]

    with pytest.raises(
        CitationValidationError,
        match="Summary batch contains no supporting citations",
    ):
        pipeline.summarize_paper()

def test_recovers_verbatim_sentence_citation(pipeline):
    pipeline.generate.return_value = "Retrieval grounds generated answers."
    result = pipeline.ask("What does retrieval do?")
    assert result.answer == "Retrieval grounds generated answers. [paper_001:p1-c1]"
    assert result.citations[0].source_id == "paper_001:p1"
    pipeline.generate.assert_called_once()


def test_missing_citation_retry(pipeline):
    pipeline.generate.side_effect = [
        "Retrieval grounds answers.",
        "Retrieval grounds answers [paper_001:p1-c1].",
    ]
    result = pipeline.ask("What does retrieval do?")
    assert len(result.citations) == 1
    assert pipeline.generate.call_count == 2


def test_missing_citation_partial_match_rejected(pipeline):
    pipeline.generate.return_value = "grounds generated answers."
    result = pipeline.ask("What does retrieval do?")
    assert result.answer == INSUFFICIENT_EVIDENCE
    assert pipeline.generate.call_count == 2


def test_retry_rejects_foreign_citation(pipeline):
    pipeline.generate.side_effect = ["Unsupported.", "Unsupported [other:p1]."]
    with pytest.raises(CitationValidationError):
        pipeline.ask("What does retrieval do?")


def test_unrelated_exact_evidence_does_not_recover_citation(pipeline):
    pipeline.generate.return_value = "Retrieval grounds generated answers."
    result = pipeline.ask("What was the funding amount?")
    assert result.answer == INSUFFICIENT_EVIDENCE
    assert not result.citations


def test_unrelated_retry_with_citation_abstains(pipeline):
    pipeline.generate.side_effect = ["Unknown.", "Retrieval grounds generated answers. [paper_001:p1-c1]"]
    result = pipeline.ask("What was the funding amount?")
    assert result.answer == INSUFFICIENT_EVIDENCE
    assert not result.citations
