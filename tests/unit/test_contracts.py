"""Synthetic examples: no model runtime, source PDFs, or external services needed."""

from copy import deepcopy

import pytest
from pydantic import ValidationError

from backend.src.validators.concept_graph import ConceptGraph
from backend.src.validators.extraction import PaperExtraction


def evidence():
    return {"paper_id": "paper-1", "passage_id": "p1", "page": 1,
            "quote": "The method uses gradient descent."}


def extraction():
    return {"paper_id": "paper-1", "fields": [{"field_id": "method",
            "status": "reported", "value": "gradient descent", "evidence": [evidence()]}]}


def graph():
    return {"paper_id": "paper-1", "concepts": [
        {"concept_id": key, "label": key, "explanation": "Background explanation",
         "explanation_origin": "additional_background", "relevance": "Explains the method",
         "evidence": [evidence()]} for key in ("derivatives", "gradient-descent")],
        "edges": [{"prerequisite_id": "derivatives", "dependent_id": "gradient-descent"}],
        "learning_order": ["derivatives", "gradient-descent"]}


@pytest.mark.parametrize("model,payload", [(PaperExtraction, extraction), (ConceptGraph, graph)])
def test_json_roundtrip_and_schema(model, payload):
    result = model.model_validate(payload())
    assert model.model_validate_json(result.model_dump_json()) == result
    assert model.model_json_schema()["additionalProperties"] is False


@pytest.mark.parametrize("status", ["not_reported", "not_applicable", "needs_review"])
def test_missing_values_have_explicit_status(status):
    data = extraction()
    data["fields"] = [{"field_id": "accuracy", "status": status, "reason": "Synthetic case"}]
    assert PaperExtraction.model_validate(data).fields[0].value is None


@pytest.mark.parametrize("patch", [
    {"value": None}, {"value": " "}, {"evidence": []}, {"status": "unknown"},
    {"status": "not_reported", "reason": "Absent"}, {"unexpected": True},
    {"evidence": [{**evidence(), "page": 0}]},
    {"evidence": [{**evidence(), "page": "1"}]},
    {"evidence": [{**evidence(), "paper_id": "other-paper"}]},
])
def test_invalid_extraction(patch):
    data = extraction()
    data["fields"][0].update(patch)
    with pytest.raises(ValidationError):
        PaperExtraction.model_validate(data)


def test_duplicate_fields_rejected():
    data = extraction()
    data["fields"].append(deepcopy(data["fields"][0]))
    with pytest.raises(ValidationError):
        PaperExtraction.model_validate(data)


@pytest.mark.parametrize("case", ["duplicate", "dangling", "self", "cycle", "order",
                                  "missing", "repeated", "foreign", "unlabeled", "no_evidence"])
def test_invalid_graph(case):
    data = graph()
    if case == "duplicate":
        data["concepts"].append(deepcopy(data["concepts"][0]))
    elif case == "dangling":
        data["edges"][0]["prerequisite_id"] = "missing"
    elif case == "self":
        data["edges"][0]["dependent_id"] = "derivatives"
    elif case == "cycle":
        data["edges"].append({"prerequisite_id": "gradient-descent", "dependent_id": "derivatives"})
    elif case == "order":
        data["learning_order"].reverse()
    elif case == "missing":
        data["learning_order"].pop()
    elif case == "repeated":
        data["edges"].append(deepcopy(data["edges"][0]))
    elif case == "foreign":
        data["concepts"][0]["evidence"][0]["paper_id"] = "other"
    elif case == "unlabeled":
        del data["concepts"][0]["explanation_origin"]
    else:
        data["concepts"][0]["evidence"] = []
    with pytest.raises(ValidationError):
        ConceptGraph.model_validate(data)
