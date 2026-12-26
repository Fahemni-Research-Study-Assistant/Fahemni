"""Week 6 extraction fixes (#28): quote repair, mixed-up rows and missed results."""

import json

import pytest
from app.extraction.builder import build_extraction
from app.extraction.prompt import SYSTEM_PROMPT, reply_schema

SETUP = "We train logistic regression and TinyBERT."
FIRST = "Logistic regression reaches 84.1% accuracy on the Review Sentiment dataset."
SECOND = "On the News Topics dataset, TinyBERT reaches 88.7% accuracy."
PAPER = {"paper_id": "paper", "passages": [
    {"passage_id": "a", "page_number": 1, "text": f"The task is text classification.\n{SETUP}"},
    {"passage_id": "b", "page_number": 2, "text": f"3. Results\n{FIRST}\n{SECOND}"},
]}
FIELDS = [{"field_id": f, "description": f} for f in ("task", "model", "dataset", "accuracy")]


def says(value, quote, passage="P1"):
    return {"status": "reported", "value": value,
            "evidence": [{"passage_id": passage, "quote": quote}]}


def extract(rows=(), paper=None, source=PAPER):
    class Model:
        model_name = "fake"

        def chat_json(self, system, user, schema):
            return {"experiments": list(rows), "paper": paper or {}}

    extraction, warnings = build_extraction(source, FIELDS, Model())
    return {f["field_id"]: f for f in extraction["fields"]}, warnings


def test_name_is_proven_by_the_result_quote_of_its_own_row():
    fields, warnings = extract([{"model": says("logistic regression", FIRST, "P2"),
                                 "dataset": says("Review Sentiment", SETUP),
                                 "accuracy": says("84.1%", FIRST, "P2")}])
    assert fields["exp1.dataset"]["status"] == "reported"
    assert fields["exp1.dataset"]["evidence"] == [
        {"paper_id": "paper", "passage_id": "b", "page": 2, "quote": FIRST}]
    assert any("replaced by the sentence" in w for w in warnings)


def test_name_from_another_result_is_not_accepted():
    """News Topics is in the paper, but not next to this row's result."""
    fields, _ = extract([{"dataset": says("News Topics", SETUP),
                          "accuracy": says("84.1%", FIRST, "P2")}])
    assert fields["exp1.dataset"]["status"] == "needs_review"


def test_number_with_a_changed_quote_uses_the_only_sentence_that_states_it():
    fields, _ = extract([{"accuracy": says("88.7%", "TinyBERT got 88.7% for the news", "P2")}])
    assert fields["exp1.accuracy"]["evidence"][0]["quote"] == SECOND


def test_number_stated_in_two_sentences_stays_in_review():
    text = "Alpha reaches 88.7% accuracy. In an older study, Beta also reached 88.7%."
    source = {"paper_id": "paper", "passages": [
        {"passage_id": "a", "page_number": 1, "text": text}]}
    fields, _ = extract([{"accuracy": says("88.7%", "Gamma obtains a score of 88.7%")}],
                        source=source)
    assert fields["exp1.accuracy"]["status"] == "needs_review"


@pytest.mark.parametrize("value", ["8.7%", "88%", "87.8%"])
def test_part_of_a_number_is_never_accepted(value):
    fields, _ = extract([{"accuracy": says(value, SECOND, "P2")}])
    assert fields["exp1.accuracy"]["status"] == "needs_review"


def test_paper_level_value_uses_the_sentence_that_states_it():
    fields, _ = extract(paper={"task": says("Text classification", SETUP)})
    assert fields["task"]["evidence"][0]["quote"] == "The task is text classification."


def test_value_that_is_not_in_the_paper_stays_in_review():
    fields, _ = extract(paper={"task": says("image classification", SETUP)})
    assert fields["task"]["status"] == "needs_review"


def test_result_given_to_the_wrong_model_is_flagged():
    """Recorded Week 5 error: 88.7% was shown as logistic regression."""
    fields, _ = extract([
        {"model": says("logistic regression", SETUP), "accuracy": says("84.1%", FIRST, "P2")},
        {"model": says("TinyBERT", SETUP), "accuracy": says("88.7%", SECOND, "P2")},
        {"model": says("logistic regression", SETUP), "accuracy": says("88.7%", SECOND, "P2")},
    ])
    assert fields["exp1.model"]["status"] == fields["exp2.model"]["status"] == "reported"
    assert fields["exp3.model"]["status"] == "needs_review"
    assert "names 'TinyBERT', not 'logistic regression'" in fields["exp3.model"]["reason"]


def test_two_results_in_one_sentence_are_not_flagged():
    text = "On Roads, Alpha scores 91.7%, while Beta scores 94.3%."
    source = {"paper_id": "paper", "passages": [
        {"passage_id": "a", "page_number": 1, "text": text}]}
    fields, _ = extract([{"model": says("Alpha", text), "accuracy": says("91.7%", text)},
                         {"model": says("Beta", text), "accuracy": says("94.3%", text)}],
                        source=source)
    assert {f["status"] for k, f in fields.items() if k.startswith("exp")} == {"reported"}


def test_left_out_result_gives_a_warning():
    row = {"model": says("logistic regression", FIRST, "P2"),
           "accuracy": says("84.1%", FIRST, "P2")}
    fields, warnings = extract([row])
    assert "exp2.accuracy" not in fields
    missed = [w for w in warnings if "was not extracted" in w]
    assert len(missed) == 1 and "88.7%" in missed[0] and "Page 2" in missed[0]


def test_no_warning_when_every_result_is_extracted():
    _, warnings = extract([{"accuracy": says("84.1%", FIRST, "P2")},
                           {"accuracy": says("88.7%", SECOND, "P2")}])
    assert not any("was not extracted" in w for w in warnings)


def test_rows_are_asked_for_before_the_paper_part():
    """Asked first for the paper part, Qwen answered 'not reported' for every result."""
    assert list(reply_schema(["model"])["properties"]) == ["experiments", "paper"]
    example = SYSTEM_PROMPT[SYSTEM_PROMPT.index("Example reply"):]
    assert example.index('"experiments"') < example.index('"paper"')


def test_example_has_no_unreported_answer_to_copy():
    """Qwen copied "optimizer: not_reported" from an earlier example into every paper."""
    example = SYSTEM_PROMPT[SYSTEM_PROMPT.index("Example reply"):]
    reply = json.loads(example[example.index("{"):])
    answers = [a for row in [reply["paper"], *reply["experiments"]] for a in row.values()]
    assert {a["status"] for a in answers} == {"reported"}
