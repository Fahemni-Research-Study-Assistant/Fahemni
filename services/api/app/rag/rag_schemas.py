
"""Validated data contracts for Fahemni's RAG pipeline."""

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RAGRequest(BaseModel):
    """A student's question about a research paper."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    paper_id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    top_k: int = Field(default=3, ge=1, le=20)


class RetrievedPassage(BaseModel):
    """A passage returned by the semantic retriever."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    paper_id: str = Field(min_length=1)
    passage_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    score: float = Field(ge=-1.0, le=1.0)
    page_number: int | None = Field(default=None, ge=1)
    source_id: str | None = Field(default=None, min_length=1)
    section_title: str | None = Field(default=None, min_length=1)
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=1)

    @field_validator("score", mode="before")
    @classmethod
    def correct_score_rounding(cls, value):
        """Correct negligible floating-point deviations."""
        if isinstance(value, (int, float)):
            tolerance = 1e-6

            if 1.0 < value <= 1.0 + tolerance:
                return 1.0

            if -1.0 - tolerance <= value < -1.0:
                return -1.0

        return value


class Citation(BaseModel):
    """A reference to a passage supporting an answer."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    paper_id: str = Field(min_length=1)
    passage_id: str = Field(min_length=1)
    page_number: int | None = Field(default=None, ge=1)
    source_id: str | None = Field(default=None, min_length=1)
    section_title: str | None = Field(default=None, min_length=1)
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=1)


class RAGResponse(BaseModel):
    """A generated answer with supporting citations."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    paper_id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    citations: list[Citation] = Field(default_factory=list)
    model_name: str = Field(min_length=1)


def build_grounded_prompt(
    question: str,
    passages: list[RetrievedPassage],
) -> str:
    """Build a source-grounded prompt using retrieved passages."""

    if not question.strip():
        raise ValueError("Question cannot be blank.")

    if not passages:
        raise ValueError("At least one passage is required.")

    context_parts = []

    for passage in passages:
        context_parts.append(
            f"[{passage.paper_id}:{passage.passage_id}]\n"
            f"{passage.text}"
        )

    context = "\n\n".join(context_parts)

    return (
        "You are Fahemni, a research-paper learning assistant.\n"
        "Answer the student's question using only the supplied passages.\n"
        "Do not invent facts or references.\n"
        "If the passages do not contain enough information, "
        "say that the available evidence is insufficient.\n"
        "Cite supporting passages using their identifiers "
        "in square brackets, such as [paper_001:p1].\n\n"
        f"Passages:\n{context}\n\n"
        f"Question: {question.strip()}\n\n"
        "Answer:"
    )
