"""ConceptGraph 1.1 (API) vs the Week 1 schema 1.0 contract (Phase 2 review finding 3).

1.1 only adds fields, but the 1.0 contract forbids unknown fields, so a 1.0 consumer
needs to_schema_1_0(). Uses the committed real-model output as the 1.1 sample.
"""

import importlib
import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.src.validators.concept_graph import ConceptGraph as Graph10

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "docs" / "api" / "concept-graph-e2e" / "sample_concept_paper.graph.json"


@pytest.fixture(scope="module")
def v11():
    sys.path.insert(0, str(ROOT / "services" / "api"))
    try:
        yield importlib.import_module("app.concepts.contract")
    finally:
        sys.path.remove(str(ROOT / "services" / "api"))


@pytest.fixture
def graph11():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def test_sample_is_valid_schema_1_1(v11, graph11):
    assert v11.ConceptGraph.model_validate(graph11).schema_version == "1.1"


def test_raw_1_1_payload_is_rejected_by_the_1_0_contract(graph11):
    """The incompatibility: 1.0 forbids the fields 1.1 adds."""
    with pytest.raises(ValidationError):
        Graph10.model_validate(graph11)


def test_converted_graph_passes_the_real_1_0_contract(v11, graph11):
    converted = v11.to_schema_1_0(graph11)
    result = Graph10.model_validate(converted)
    assert result.schema_version == "1.0"
    assert result.learning_order == graph11["learning_order"]
    assert len(result.concepts) == len(graph11["concepts"])


def test_conversion_keeps_every_1_0_field_unchanged(v11, graph11):
    converted = v11.to_schema_1_0(graph11)
    original = deepcopy(graph11)
    for field in ("paper_id", "edges", "learning_order"):
        assert converted[field] == original[field]
    for before, after in zip(original["concepts"], converted["concepts"], strict=True):
        assert after == {k: v for k, v in before.items() if k != "relevance_score"}


def test_1_1_adds_fields_and_removes_none(v11):
    def names(schema, definition=None):
        part = schema["$defs"][definition] if definition else schema
        return set(part["properties"])

    s10, s11 = Graph10.model_json_schema(), v11.ConceptGraph.model_json_schema()
    assert names(s10) <= names(s11)
    assert names(s11) - names(s10) == set(v11.ADDED_IN_1_1["graph"])
    for definition in ("Concept", "Evidence", "PrerequisiteEdge"):
        assert names(s10, definition) <= names(s11, definition)
    assert names(s11, "Concept") - names(s10, "Concept") == set(v11.ADDED_IN_1_1["concept"])


def test_conversion_rejects_an_invalid_graph(v11, graph11):
    graph11["learning_order"].reverse()  # prerequisites after dependents
    with pytest.raises(ValidationError):
        v11.to_schema_1_0(graph11)
