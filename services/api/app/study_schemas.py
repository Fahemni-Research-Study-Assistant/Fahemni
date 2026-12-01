"""Persistence contracts accept Rama's 1.0 and 1.1 graphs without importing her branch."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]
Key = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[a-zA-Z0-9_-]+$"
    ),
]
Origin = Literal["paper", "additional_background"]
Page = Annotated[int, Field(strict=True, ge=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True, allow_inf_nan=False)


class NoteWrite(Contract):
    text: Text
    passage_id: UUID | None = None
    page_number: Page | None = None


class NoteRead(NoteWrite):
    note_id: UUID
    paper_id: UUID
    source_id: str | None
    created_at: datetime
    updated_at: datetime


class JargonWrite(Contract):
    term: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    definition: Text
    explanation_origin: Origin = "additional_background"
    passage_id: UUID | None = None
    page_number: Page | None = None
    quote: Text | None = None

    @model_validator(mode="after")
    def evidence_required(self):
        if self.quote is not None and self.passage_id is None:
            raise ValueError("A quote requires a passage_id.")
        if self.explanation_origin == "paper" and (self.passage_id is None or self.quote is None):
            raise ValueError("Paper-origin definitions require a passage and quote.")
        return self


class JargonRead(JargonWrite):
    jargon_id: UUID
    paper_id: UUID
    source_id: str | None
    created_at: datetime
    updated_at: datetime


class Evidence(Contract):
    paper_id: UUID
    passage_id: UUID
    page: Page
    quote: Text


class ConceptWrite(Contract):
    concept_id: Key
    label: Text
    explanation: Text
    explanation_origin: Origin
    relevance: Text
    relevance_score: Annotated[float, Field(ge=0, le=1)] | None = None
    evidence: list[Evidence] = Field(min_length=1, max_length=100)


class ConceptRead(ConceptWrite):
    record_id: UUID
    paper_id: UUID
    is_known: bool
    created_at: datetime
    updated_at: datetime


class KnownWrite(Contract):
    is_known: Annotated[bool, Field(strict=True)]


class Edge(Contract):
    prerequisite_id: Key
    dependent_id: Key


class GraphWrite(Contract):
    schema_version: Literal["1.0", "1.1"]
    paper_id: UUID
    concepts: list[ConceptWrite] = Field(min_length=1, max_length=200)
    edges: list[Edge] = Field(default_factory=list, max_length=20000)
    learning_order: list[Key] = Field(max_length=200)
    model: Text | None = None
    warnings: list[Text] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def valid_graph(self):
        ids = [c.concept_id for c in self.concepts]
        if len(ids) != len(set(ids)):
            raise ValueError("Concept IDs must be unique.")
        if len(self.learning_order) != len(ids) or set(self.learning_order) != set(ids):
            raise ValueError("Learning order must contain every concept exactly once.")
        if any(ev.paper_id != self.paper_id for c in self.concepts for ev in c.evidence):
            raise ValueError("Evidence must belong to the graph's paper.")
        position = {key: i for i, key in enumerate(self.learning_order)}
        pairs = [(e.prerequisite_id, e.dependent_id) for e in self.edges]
        if len(pairs) != len(set(pairs)):
            raise ValueError("Duplicate prerequisite edge.")
        for first, second in pairs:
            if (
                first not in position
                or second not in position
                or position[first] >= position[second]
            ):
                raise ValueError(
                    "Edges must refer to known concepts, with prerequisites first and no cycles."
                )
        if self.schema_version == "1.1" and (
            self.model is None or any(c.relevance_score is None for c in self.concepts)
        ):
            raise ValueError("Schema 1.1 requires model and relevance scores.")
        if self.schema_version == "1.0" and (
            self.model is not None
            or self.warnings
            or any(c.relevance_score is not None for c in self.concepts)
        ):
            raise ValueError("Schema 1.0 cannot contain 1.1 extensions.")
        return self
