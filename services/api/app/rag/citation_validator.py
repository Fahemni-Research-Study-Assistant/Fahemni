
"""Validate citations against passages retrieved by Fahemni."""
from collections.abc import Sequence

from app.rag.rag_schemas import Citation, RetrievedPassage


class CitationValidationError(ValueError):
    """Raised when a citation cannot be supported by retrieved passages."""


def validate_citations(
    citations: Sequence[Citation],
    retrieved_passages: Sequence[RetrievedPassage],
    expected_paper_id: str,
) -> list[Citation]:
    """Ensure every citation refers to a passage from the requested paper."""

    if not expected_paper_id.strip():
        raise CitationValidationError("Paper ID cannot be blank.")

    if not retrieved_passages:
        raise CitationValidationError(
            "Cannot validate citations without retrieved passages."
        )

    available_passages = {
        (passage.paper_id, passage.passage_id): passage
        for passage in retrieved_passages
    }

    validated = []
    seen = set()

    for citation in citations:
        if citation.paper_id != expected_paper_id:
            raise CitationValidationError(
                f"Citation references a different paper: {citation.paper_id}"
            )

        key = (citation.paper_id, citation.passage_id)

        if key not in available_passages:
            raise CitationValidationError(
                f"Unsupported citation: {citation.paper_id}:{citation.passage_id}"
            )

        if key in seen:
            raise CitationValidationError(
                f"Duplicate citation: {citation.paper_id}:{citation.passage_id}"
            )

        passage = available_passages[key]

        # Verify page number when the retrieved passage provides one.
        passage_page = getattr(passage, "page_number", None)

        if (
            citation.page_number is not None
            and passage_page is not None
            and citation.page_number != passage_page
        ):
            raise CitationValidationError(
                f"Incorrect page number for citation: {citation.passage_id}"
            )

        seen.add(key)
        validated.append(citation)

    return validated
