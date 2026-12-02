"""API contracts for Fahemni's study features."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.rag.rag_schemas import Citation


class APIModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class AskRequest(APIModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=3, ge=1, le=20)


class SectionSummaryRequest(APIModel):
    section_title: str = Field(min_length=1, max_length=200)


class JargonRequest(APIModel):
    term: str = Field(min_length=1, max_length=300)
    top_k: int = Field(default=3, ge=1, le=20)


class SummaryResponse(APIModel):
    paper_id: str
    content: str = Field(min_length=1)
    citations: list[Citation]
    passage_count: int = Field(ge=1)
    batch_count: int = Field(ge=1)
    model_name: str


class SectionSummaryResponse(SummaryResponse):
    section_title: str


class JargonResponse(APIModel):
    paper_id: str
    term: str
    content: str = Field(min_length=1)
    citations: list[Citation]


class PaperEvidence(APIModel):
    label: Literal["paper_evidence"]
    content: str = Field(min_length=1)
    citations: list[Citation]


class GeneralBackground(APIModel):
    label: Literal["general_background"]
    content: str = Field(min_length=1)
    citations: list[Citation] = Field(
        default_factory=list,
        max_length=0,
    )


class BackgroundResponse(APIModel):
    paper_id: str
    term: str
    paper_evidence: PaperEvidence
    general_background: GeneralBackground