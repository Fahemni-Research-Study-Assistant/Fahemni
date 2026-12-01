"""Concept graph contract returned by the API.

Schema 1.1 = the Week 1 contract (backend/src/validators/concept_graph.py, 1.0)
plus `relevance_score`, the `model` that produced the graph, and `warnings`
about model output that was discarded. It lives here because the API's Docker
image cannot import backend/src.
Prerequisite edges point from the prerequisite to the dependent concept.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(Contract):
    paper_id: Text
    passage_id: Text
    page: Annotated[int, Field(strict=True, ge=1)]
    quote: Text


class Concept(Contract):
    concept_id: Text
    label: Text
    explanation: Text
    explanation_origin: Literal["paper", "additional_background"]
    relevance: Text
    relevance_score: Annotated[float, Field(ge=0, le=1)]
    evidence: list[Evidence] = Field(min_length=1)


class PrerequisiteEdge(Contract):
    prerequisite_id: Text
    dependent_id: Text


class ConceptGraph(Contract):
    schema_version: Literal["1.1"] = "1.1"
    paper_id: Text
    model: Text
    concepts: list[Concept] = Field(min_length=1)
    edges: list[PrerequisiteEdge] = Field(default_factory=list)
    learning_order: list[Text]
    warnings: list[Text] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_graph(self):
        ids = [c.concept_id for c in self.concepts]
        if len(ids) != len(set(ids)):
            raise ValueError("concept IDs must be unique")
        if len(self.learning_order) != len(ids) or set(self.learning_order) != set(ids):
            raise ValueError("learning order must contain every concept exactly once")
        if any(e.paper_id != self.paper_id for c in self.concepts for e in c.evidence):
            raise ValueError("concept evidence must belong to the active paper")
        positions = {key: i for i, key in enumerate(self.learning_order)}
        seen = set()
        for edge in self.edges:
            pair = (edge.prerequisite_id, edge.dependent_id)
            if pair in seen:
                raise ValueError("duplicate prerequisite edge")
            seen.add(pair)
            if any(key not in positions for key in pair):
                raise ValueError("edge endpoints must reference existing concepts")
            if positions[pair[0]] >= positions[pair[1]]:
                raise ValueError("prerequisites must precede dependents; cycles are invalid")
        return self


# Fields schema 1.1 adds on top of 1.0. Everything else is identical.
ADDED_IN_1_1 = {"graph": ("model", "warnings"), "concept": ("relevance_score",)}


def to_schema_1_0(graph: dict) -> dict:
    """Convert a schema 1.1 graph for a schema 1.0 consumer.

    1.1 only adds fields, but the 1.0 contract forbids unknown fields and accepts
    only schema_version "1.0", so the added fields are removed. No 1.0 field
    changes meaning: concepts, evidence, edges and learning_order are kept as-is.
    """
    ConceptGraph.model_validate(graph)
    result = {k: v for k, v in graph.items() if k not in ADDED_IN_1_1["graph"]}
    result["schema_version"] = "1.0"
    result["concepts"] = [
        {k: v for k, v in concept.items() if k not in ADDED_IN_1_1["concept"]}
        for concept in graph["concepts"]
    ]
    return result
