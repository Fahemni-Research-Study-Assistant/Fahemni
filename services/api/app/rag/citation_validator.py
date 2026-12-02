"""Validate citations against passages retrieved by Fahemni."""

from collections.abc import Sequence

from app.rag.rag_schemas import Citation, RetrievedPassage


class CitationValidationError(ValueError):
    """Raised when a citation cannot be supported by retrieved passages."""


SOURCE_FIELDS = (
    "page_number",
    "source_id",
    "section_title",
    "start_offset",
    "end_offset",
)


def validate_citations(
    citations: Sequence[Citation],
    retrieved_passages: Sequence[RetrievedPassage],
    expected_paper_id: str,
) -> list[Citation]:
    """Validate citation identity and source metadata."""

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

        for field in SOURCE_FIELDS:
            supplied = getattr(citation, field)
            expected = getattr(passage, field)

            if supplied is not None and supplied != expected:
                field_name = field.replace("_", " ")

                raise CitationValidationError(
                    f"Incorrect {field_name} for citation: "
                    f"{citation.passage_id}"
                )

        canonical = Citation(
            paper_id=passage.paper_id,
            passage_id=passage.passage_id,
            page_number=passage.page_number,
            source_id=passage.source_id,
            section_title=passage.section_title,
            start_offset=passage.start_offset,
            end_offset=passage.end_offset,
        )

        seen.add(key)
        validated.append(canonical)

    return validated