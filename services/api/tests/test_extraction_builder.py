"""Custom-field extraction builder with a fake model: no Ollama, database or Redis."""

from uuid import uuid4

import pytest

from app.extraction.builder import (
    MAX_FIELDS,
    NO_ANSWER,
    ExtractionError,
    build_extraction,
    role_of,
    value_in_quotes,
)
from app.extraction.prompt import PROMPT_VERSION
from app.services.workflow_store import validate_requested_output
from app.workflow_schemas import ExtractionWrite

PAPER_ID = str(uuid4())
P1, P2 = str(uuid4()), str(uuid4())
PAPER = {"paper_id": PAPER_ID, "passages": [
    {"passage_id": P1, "page_number": 1,
     "text": "We study question answering on two public benchmarks."},
    {"passage_id": P2, "page_number": 2,
     "text": "Model Alpha reaches 91.2% accuracy on Dataset X.\n"
             "Model Beta reaches 85.0% accuracy on Dataset Y."},
]}
FIELDS = [
    {"field_id": "task", "description": "Research task studied"},
    {"field_id": "model", "description": "Model evaluated"},
    {"field_id": "dataset", "description": "Evaluation dataset"},
    {"field_id": "accuracy", "description": "Reported accuracy"},
    {"field_id": "optimizer", "description": "Training optimizer"},
]


def item(field_id, value=None, quote=None, experiment=0, status="reported", passage="P2",
         reason=None):
    entry = {"field_id": field_id, "experiment": experiment, "status": status}
    if value is not None:
        entry["value"] = value
    if reason is not None:
        entry["reason"] = reason
    if quote is not None:
        entry["evidence"] = [{"passage_id": passage, "quote": quote}]
    return entry


ALPHA = "Model Alpha reaches 91.2% accuracy on Dataset X."
BETA = "Model Beta reaches 85.0% accuracy on Dataset Y."


def good_reply():
    return {"fields": [
        item("task", "question answering", "We study question answering", passage="P1"),
        item("model", "Model Alpha", ALPHA, experiment=1),
        item("dataset", "Dataset X", ALPHA, experiment=1),
        item("accuracy", "91.2%", ALPHA, experiment=1),
        item("model", "Model Beta", BETA, experiment=2),
        item("dataset", "Dataset Y", BETA, experiment=2),
        item("accuracy", "85.0%", BETA, experiment=2),
        item("optimizer", status="not_reported", reason="No optimizer is named."),
    ]}


def as_reply(items):
    """Flat test items -> {"paper": {...}, "experiments": [{...}, ...]}."""
    paper, rows = {}, {}
    for entry in items:
        answer = {k: v for k, v in entry.items() if k not in ("field_id", "experiment")}
        number = entry.get("experiment", 0)
        target = paper if number == 0 else rows.setdefault(number, {})
        target[entry["field_id"]] = answer
    return {"paper": paper, "experiments": [rows[n] for n in sorted(rows)]}


class FakeModel:
    model_name = "fake-qwen"

    def __init__(self, reply):
        self.reply = as_reply(reply["fields"]) if "fields" in reply else reply
        self.prompts = []

    def chat_json(self, system, user, schema):
        self.prompts.append(user)
        return self.reply


def by_id(extraction):
    return {f["field_id"]: f for f in extraction["fields"]}


def test_builds_linked_experiments_that_storage_accepts():
    extraction, warnings = build_extraction(PAPER, FIELDS, FakeModel(good_reply()))
    fields = by_id(extraction)

    assert warnings == []
    assert extraction["model"] == "fake-qwen"
    assert extraction["prompt_version"] == PROMPT_VERSION
    assert fields["task"]["value"] == "question answering"
    assert fields["exp1.model"]["value"] == "Model Alpha"
    assert fields["exp1.accuracy"]["value"] == "91.2%"
    assert fields["exp2.dataset"]["value"] == "Dataset Y"
    assert fields["optimizer"]["status"] == "not_reported"
    evidence = fields["exp2.accuracy"]["evidence"][0]
    assert evidence == {"paper_id": PAPER_ID, "passage_id": P2, "page": 2, "quote": BETA}
    # Salma's contract and requested-role check accept it as-is
    validate_requested_output(FIELDS, ExtractionWrite.model_validate(extraction))


def test_prompt_sends_field_descriptions_and_passages():
    model = FakeModel(good_reply())
    build_extraction(PAPER, FIELDS, model)
    assert '"accuracy": Reported accuracy' in model.prompts[0]
    assert "[passage_id=P2 page=2]" in model.prompts[0]


def test_experiments_are_renumbered():
    reply = {"paper": {}, "experiments": [
        {}, {"model": as_reply([item("model", "Model Alpha", ALPHA)])["paper"]["model"]},
        {"model": as_reply([item("model", "Model Beta", BETA)])["paper"]["model"]}]}
    extraction, _ = build_extraction(PAPER, FIELDS[1:2], FakeModel(reply))
    assert set(by_id(extraction)) == {"exp1.model", "exp2.model"}


def test_value_missing_from_its_quote_needs_review():
    reply = {"fields": [item("accuracy", "99.9%", ALPHA, experiment=1)]}
    extraction, warnings = build_extraction(PAPER, FIELDS[3:4], FakeModel(reply))
    field = by_id(extraction)["exp1.accuracy"]
    assert field["status"] == "needs_review"
    assert "does not appear in its quotes" in field["reason"]
    assert "value" not in field
    assert any("needs review" in w for w in warnings)


def test_invented_quote_needs_review_and_wrong_page_is_corrected():
    reply = {"fields": [
        item("model", "Model Gamma", "Model Gamma wins everything", experiment=1),
        item("dataset", "Dataset X", ALPHA, experiment=1, passage="P1"),  # cited wrong page
    ]}
    extraction, warnings = build_extraction(PAPER, FIELDS[1:3], FakeModel(reply))
    fields = by_id(extraction)
    assert fields["exp1.model"]["status"] == "needs_review"
    assert fields["exp1.dataset"]["evidence"][0]["page"] == 2
    assert any("quote(s) not found" in w for w in warnings)


def test_every_requested_field_gets_an_answer():
    reply = {"paper": {"learning_rate": {"status": "reported", "value": "0.01"},  # unrequested
                       "dataset": {"status": "maybe"}},                          # malformed
             "experiments": [
                 {"model": {"status": "reported", "value": "Model Alpha",
                            "evidence": [{"passage_id": "P2", "quote": ALPHA}]}},
                 "nonsense"]}
    extraction, warnings = build_extraction(PAPER, FIELDS, FakeModel(reply))
    fields = by_id(extraction)
    assert fields["exp1.model"]["value"] == "Model Alpha"
    for role in ("task", "dataset", "accuracy", "optimizer"):
        assert fields[role] == {"field_id": role, "status": "needs_review",
                                "reason": NO_ANSWER, "evidence": []}
    text = " ".join(warnings)
    for expected in ("not requested", "Dropped 'dataset' in paper", "Dropped experiment 2"):
        assert expected in text
    validate_requested_output(FIELDS, ExtractionWrite.model_validate(extraction))


def test_paper_level_duplicate_of_experiment_field_is_dropped():
    reply = {"fields": [
        item("accuracy", "91.2% and 85.0%", ALPHA + " " + BETA),  # combined, paper level
        item("accuracy", "91.2%", ALPHA, experiment=1),
        item("accuracy", "85.0%", BETA, experiment=2),
    ]}
    extraction, warnings = build_extraction(PAPER, FIELDS[3:4], FakeModel(reply))
    assert set(by_id(extraction)) == {"exp1.accuracy", "exp2.accuracy"}
    assert any("Dropped paper-level 'accuracy'" in w for w in warnings)


def test_reply_schema_only_allows_requested_fields():
    from app.extraction.prompt import reply_schema

    schema = reply_schema(["model", "accuracy"])
    row = schema["properties"]["paper"]
    assert set(row["properties"]) == {"model", "accuracy"}
    assert row["additionalProperties"] is False
    assert schema["properties"]["experiments"]["items"] == row


def test_status_rules_of_the_storage_contract():
    reply = {"fields": [
        item("task", status="reported", quote="We study question answering", passage="P1"),
        item("optimizer", status="not_reported"),
        item("model", status="not_applicable"),
        item("dataset", status="needs_review"),
    ]}
    extraction, _ = build_extraction(PAPER, FIELDS[:3] + FIELDS[4:], FakeModel(reply))
    fields = by_id(extraction)
    assert fields["task"]["status"] == "needs_review"  # reported without a value
    for fid in ("optimizer", "model", "dataset"):
        assert fields[fid]["reason"] and "value" not in fields[fid]
    ExtractionWrite.model_validate(extraction)


@pytest.mark.parametrize("paper,reply", [
    (PAPER, {"wrong": []}),
    (PAPER, "text"),
    (PAPER, ["not", "an", "object"]),
    ({"paper_id": PAPER_ID, "passages": [{"passage_id": P1, "page_number": 1, "text": " "}]},
     good_reply()),
])
def test_unusable_input_raises(paper, reply):
    with pytest.raises(ExtractionError):
        build_extraction(paper, FIELDS, FakeModel(reply))


def padded(count):
    """`count` fields with accuracy LAST, so it would fall into a later group."""
    filler = [{"field_id": f"extra{i}", "description": "Filler"} for i in range(count - 3)]
    return [FIELDS[1], FIELDS[2], *filler, FIELDS[3]]


def test_fields_at_the_limit_stay_linked_in_one_call():
    """Review of #13: model, dataset and result must keep one experiment number."""
    model = FakeModel(good_reply())
    extraction, _ = build_extraction(PAPER, padded(MAX_FIELDS), model)
    fields = by_id(extraction)
    assert len(model.prompts) == 1
    assert [fields[f"exp1.{r}"]["value"] for r in ("model", "dataset", "accuracy")] == [
        "Model Alpha", "Dataset X", "91.2%"]
    assert [fields[f"exp2.{r}"]["value"] for r in ("model", "dataset", "accuracy")] == [
        "Model Beta", "Dataset Y", "85.0%"]
    assert "exp3.accuracy" not in fields


def test_more_fields_than_the_limit_are_rejected_before_the_model_call():
    model = FakeModel(good_reply())
    with pytest.raises(ExtractionError, match=f"at most {MAX_FIELDS}"):
        build_extraction(PAPER, padded(MAX_FIELDS + 1), model)
    assert model.prompts == []


@pytest.mark.parametrize("value,quotes,expected", [
    ("91.2%", [ALPHA], True),
    ("Dataset  x", [ALPHA], True),
    ("Model Alpha (base)", [ALPHA + " The base variant"], True),
    ("Model Gamma", [ALPHA], False),
    ("", [ALPHA], False),
])
def test_value_in_quotes(value, quotes, expected):
    assert value_in_quotes(value, quotes) is expected


def test_role_of():
    assert role_of("exp12.model") == "model"
    assert role_of("experiment.type") == "experiment.type"
    assert role_of("exp0.model") == "exp0.model"
