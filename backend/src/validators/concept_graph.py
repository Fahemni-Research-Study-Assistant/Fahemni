"""Prerequisite edges point from prerequisite to dependent concept."""

from typing import Literal

from pydantic import Field, model_validator

from .extraction import Contract, Evidence, Text


class Concept(Contract):
    concept_id: Text
    label: Text
    explanation: Text
    explanation_origin: Literal["paper", "additional_background"]
    relevance: Text
    evidence: list[Evidence] = Field(min_length=1)


class PrerequisiteEdge(Contract):
    prerequisite_id: Text
    dependent_id: Text


class ConceptGraph(Contract):
    schema_version: Literal["1.0"] = "1.0"
    paper_id: Text
    concepts: list[Concept]
    edges: list[PrerequisiteEdge] = Field(default_factory=list)
    learning_order: list[Text]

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
