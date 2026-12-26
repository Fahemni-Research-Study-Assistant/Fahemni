"""The acceptance check must fail when something is wrong (Week 6, Rama, #28)."""

import pytest
from app.extraction.acceptance import LIMITS, judge_batch, judge_quotes, judge_scores

BATCH = {"papers": 20, "finished": 19, "failed": 1, "problems": [], "unexpected_failures": {},
         "recovery": "automatic", "interrupted_papers": 2, "values": {"f1": 1.0}}
PAGES = {"paper": {1: "AlphaNet reaches 91.2% accuracy\non the StreetSigns dataset."}}


def field(**changes):
    return {"field_id": "accuracy", "status": "reported", "value": "91.2%",
            "evidence": [{"page": 1, "quote": "AlphaNet reaches 91.2% accuracy on"}], **changes}


def quotes(*fields):
    return judge_quotes([{"paper_id": "paper", "fields": list(fields)}], PAGES)


@pytest.mark.parametrize("limits", LIMITS.values())
def test_scores_pass_at_the_limit_and_fail_below_it(limits):
    assert judge_scores("scores", dict(limits), limits)["passed"]
    for key in limits:
        low = judge_scores("scores", {**limits, key: limits[key] - 0.001}, limits)
        assert not low["passed"] and key in low["detail"]
        assert not judge_scores("scores", {**limits, key: None}, limits)["passed"]


def test_recovered_batch_passes():
    assert judge_batch(BATCH)["passed"]


@pytest.mark.parametrize("change", [
    {"finished": 18}, {"failed": 2}, {"problems": ["a paper has more than one saved result"]},
    {"unexpected_failures": {"3": "boom"}}, {"recovery": None}, {"interrupted_papers": 0},
    {"values": None}, {"values": {"f1": 0.99}},
])
def test_batch_with_a_problem_fails(change):
    assert not judge_batch({**BATCH, **change})["passed"]


def test_real_quotes_pass():
    assert quotes(field(), field(status="not_reported", value=None, evidence=[]))["passed"]


@pytest.mark.parametrize("change", [
    {"evidence": []},
    {"evidence": [{"page": 1, "quote": "BetaNet reaches 91.2%"}]},
    {"evidence": [{"page": 2, "quote": "AlphaNet reaches 91.2% accuracy"}]},
    {"status": "not_reported"},  # nothing reported at all is not a success either
])
def test_value_without_a_real_quote_fails(change):
    assert not quotes(field(**change))["passed"]
