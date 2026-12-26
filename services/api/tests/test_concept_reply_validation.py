"""Phase 2 review regressions: real explanations (finding 1) and per-concept
validation so one malformed item cannot reject a usable graph (finding 2)."""

import pytest

from app.concepts.builder import ExtractionError, build_concept_graph
from app.concepts.prompt import PROMPT_VERSION, SYSTEM_PROMPT, parse_reply

PAPER = {"paper_id": "paper-1", "passages": [
    {"passage_id": "p1", "page_number": 1,
     "text": "Gradient descent needs derivatives. The learning rate sets the step size."},
]}
QUOTE = "Gradient descent needs derivatives."


def concept(name, **overrides):
    item = {
        "name": name,
        "explanation": f"{name} is a method or idea that the paper relies on.",
        "explanation_origin": "paper",
        "relevance": f"The paper uses {name} in its main argument.",
        "importance": 3,
        "evidence": [{"passage_id": "P1", "quote": QUOTE}],
    }
    item.update(overrides)
    return item


class Model:
    model_name = "fake"

    def __init__(self, answer):
        self.answer = answer

    def chat_json(self, *args):
        return self.answer


def build(answer):
    return build_concept_graph(PAPER, Model(answer))


# ---- Finding 1: explanations must be real sentences ----------------------------------

@pytest.mark.parametrize("bad", ["P1:1", "[P2]", "P3:5", "passage_id=P1 page=2", "page 4"])
def test_reference_instead_of_explanation_is_dropped(bad):
    graph = build({"concepts": [concept("Gradient descent"), concept("Derivative", explanation=bad)]})
    assert [c["label"] for c in graph["concepts"]] == ["Gradient descent"]
    assert any("Dropped concept 'Derivative': explanation is a passage reference" in w
               for w in graph["warnings"])


@pytest.mark.parametrize("field,bad,reason", [
    ("explanation", "Derivative", "only repeats the concept name"),
    ("explanation", "Slope of things", "too short"),
    ("relevance", "P2:1", "a passage reference, not a sentence"),
])
def test_other_unusable_text_is_dropped(field, bad, reason):
    graph = build({"concepts": [concept("Gradient descent"), concept("Derivative", **{field: bad})]})
    assert [c["label"] for c in graph["concepts"]] == ["Gradient descent"]
    assert any(f"{field} is {reason}" in w for w in graph["warnings"])


def test_real_sentence_that_mentions_a_label_is_kept():
    text = "A derivative measures how fast a function changes (see P1)."
    graph = build({"concepts": [concept("Derivative", explanation=text)]})
    assert graph["concepts"][0]["explanation"] == text


def test_previous_bad_real_model_output_is_now_rejected():
    """The committed Phase 2 run had explanations like 'P1:1' for every concept."""
    answer = {"concepts": [
        concept("loss function", explanation="P1:1"),
        concept("gradient", explanation="P1:2"),
        concept("learning rate", explanation="P2:2"),
    ]}
    with pytest.raises(ExtractionError):
        build(answer)


def test_prompt_explains_the_explanation_field():
    assert PROMPT_VERSION == "concepts-v4"
    assert "Never put passage labels" in SYSTEM_PROMPT
    assert '"explanation": "Photosynthesis is' in SYSTEM_PROMPT  # worked example


# ---- Finding 2: each concept is validated on its own ---------------------------------

MALFORMED = [
    pytest.param({k: v for k, v in concept("No origin").items() if k != "explanation_origin"},
                 "explanation_origin", id="missing-field"),
    pytest.param(concept("Bad origin", explanation_origin="maybe"),
                 "explanation_origin", id="invalid-literal"),
    pytest.param(concept("Bad evidence", evidence="P1"), "evidence", id="evidence-not-a-list"),
    pytest.param(concept("Bad importance", importance="very"), "importance", id="wrong-type"),
    pytest.param("just a string", "format", id="not-an-object"),
]


@pytest.mark.parametrize("bad,field", MALFORMED)
def test_one_malformed_concept_does_not_reject_the_graph(bad, field):
    graph = build({"concepts": [concept("Gradient descent"), bad, concept("Learning rate")]})
    assert [c["label"] for c in graph["concepts"]] == ["Gradient descent", "Learning rate"]
    assert any("Dropped concept" in w and field in w for w in graph["warnings"])


def test_malformed_prerequisite_is_dropped_and_valid_ones_kept():
    answer = {
        "concepts": [concept("Derivative"), concept("Gradient descent")],
        "prerequisites": [
            {"prerequisite": "Derivative"},  # missing dependent
            42,
            {"prerequisite": "Derivative", "dependent": "Gradient descent"},
        ],
    }
    graph = build(answer)
    assert graph["edges"] == [{"prerequisite_id": "derivative", "dependent_id": "gradient-descent"}]
    assert sum("Dropped prerequisite link" in w for w in graph["warnings"]) == 2


def test_prerequisites_not_a_list_is_ignored():
    graph = build({"concepts": [concept("Derivative")], "prerequisites": "none"})
    assert graph["edges"] == []
    assert "Ignored prerequisites: not a list." in graph["warnings"]


@pytest.mark.parametrize("raw", [None, [], "text", {"concepts": "x"}, {"other": []}])
def test_reply_without_a_concept_list_is_rejected_as_a_whole(raw):
    with pytest.raises(ExtractionError):
        build(raw)


def test_parse_reply_names_the_dropped_concept():
    concepts, _, warnings = parse_reply({"concepts": [concept("Broken", explanation_origin=1)]})
    assert concepts == []
    assert warnings == ["Dropped concept 'Broken': invalid explanation_origin."]
