"""Concept-map evaluation: answer keys and scoring (#18). No model or database needed."""

import json
from pathlib import Path

import pytest
from app.concepts.evaluation import GoldGraph, evaluate, load_gold, normalize_label, summarize
from app.concepts.grounding import normalize
from app.services.pdf_extractor import extract_pdf
from pydantic import ValidationError

FIXTURES = Path(__file__).parent / "fixtures"
GOLD_FILES = sorted((FIXTURES / "concept_eval").glob("*.gold.json"))
CHECK_FILES = sorted((FIXTURES / "concept_eval" / "check").glob("*.gold.json"))  # Week 6, #28
FINAL_FILES = sorted((FIXTURES / "concept_eval" / "final").glob("*.gold.json"))  # Week 7, #33
WEEK2_GRAPH = Path(__file__).parents[3] / "docs/api/concept-graph-e2e/sample_concept_paper.graph.json"


def tiny_gold(**changes):
    data = {
        "paper": "x.pdf", "title": "x", "labelled_by": "test", "labelled_on": "2026-12-16",
        "concepts": [
            {"id": key, "label": key.replace("-", " "), "page": 1, "evidence": "quote"}
            for key in ("a", "b", "c", "d")
        ] + [{"id": "extra", "label": "extra idea", "required": False, "page": 1,
              "evidence": "quote"}],
        "links": [
            {"prerequisite": "a", "dependent": "b", "why": "w", "evidence": "q"},
            {"prerequisite": "b", "dependent": "c", "why": "w", "evidence": "q"},
        ],
        "acceptable_links": [{"prerequisite": "c", "dependent": "d", "why": "w"}],
    }
    data.update(changes)
    return GoldGraph.model_validate(data)


def graph(labels, edges=(), order=None):
    return {
        "concepts": [{"concept_id": label.replace(" ", "-"), "label": label} for label in labels],
        "edges": [{"prerequisite_id": a, "dependent_id": b} for a, b in edges],
        "learning_order": order or [label.replace(" ", "-") for label in labels],
    }


# --- answer keys -----------------------------------------------------------

@pytest.mark.parametrize("path", GOLD_FILES + CHECK_FILES + FINAL_FILES, ids=lambda p: p.name)
def test_answer_key_quotes_are_in_the_paper(path):
    """Every concept and required link is backed by text that really is in the PDF."""
    gold = load_gold(path)
    pages = {p["page_number"]: normalize(p["text"])[0]
             for p in extract_pdf((FIXTURES / gold.paper).read_bytes())["pages"]}
    whole = " ".join(pages.values())
    for concept in gold.concepts:
        assert normalize(concept.evidence)[0] in pages[concept.page], concept.id
    for link in gold.links:
        assert normalize(link.evidence)[0] in whole, (link.prerequisite, link.dependent)


def test_answer_keys_cover_three_subjects():
    assert len(GOLD_FILES) == 3
    golds = [load_gold(path) for path in GOLD_FILES]
    assert sum(len(g.links) for g in golds) == 25
    assert sum(c.required for g in golds for c in g.concepts) == 29


def test_sample_pdfs_match_their_generator():
    from fixtures.make_concept_eval_papers import PAPERS

    for name, (_, pages) in PAPERS.items():
        extracted = extract_pdf((FIXTURES / name).read_bytes())["pages"]
        assert [normalize(p["text"])[0] for p in extracted] == [normalize(t)[0] for t in pages]


@pytest.mark.parametrize("change,message", [
    ({"links": [{"prerequisite": "a", "dependent": "zzz", "why": "w", "evidence": "q"}]}, "unknown"),
    ({"links": [{"prerequisite": "a", "dependent": "a", "why": "w", "evidence": "q"}]}, "itself"),
    ({"links": [{"prerequisite": "a", "dependent": "b", "why": "w"}]}, "evidence"),
    ({"links": [{"prerequisite": "a", "dependent": "b", "why": "w", "evidence": "q"},
                {"prerequisite": "b", "dependent": "a", "why": "w", "evidence": "q"}]}, "cycle"),
    ({"acceptable_links": [{"prerequisite": "a", "dependent": "b", "why": "w"}]}, "twice"),
])
def test_invalid_answer_keys_are_rejected(change, message):
    with pytest.raises(ValidationError, match=message):
        tiny_gold(**change)


def test_a_name_cannot_belong_to_two_concepts():
    concepts = [{"id": "a", "label": "a", "aliases": ["same"], "page": 1, "evidence": "q"},
                {"id": "b", "label": "Same", "page": 1, "evidence": "q"}]
    with pytest.raises(ValidationError, match="two concepts"):
        tiny_gold(concepts=concepts, links=[
            {"prerequisite": "a", "dependent": "b", "why": "w", "evidence": "q"}],
            acceptable_links=[])


# --- scoring ---------------------------------------------------------------

def test_perfect_graph_scores_one():
    report = evaluate(graph(["a", "b", "c", "d"], [("a", "b"), ("b", "c")]), tiny_gold())
    assert report["concepts"]["f1"] == 1.0 and report["links"]["f1"] == 1.0
    assert report["order_violations"] == []


def test_labels_match_by_alias_case_and_punctuation():
    assert normalize_label("Stochastic-Gradient Descent (SGD)") == "stochastic gradient descent sgd"
    gold = load_gold(FIXTURES / "concept_eval" / "sample_concept_paper.gold.json")
    predicted = graph(["Back-Propagation", "SGD", "Partial derivatives"])
    assert evaluate(predicted, gold)["concepts"]["matched_required"] == 3


def test_link_kinds():
    predicted = graph(["a", "b", "c", "d"],
                      [("a", "b"),   # correct
                       ("a", "c"),   # implied by a -> b -> c: acceptable
                       ("c", "d"),   # listed as acceptable
                       ("c", "b"),   # reversed
                       ("d", "a"),   # wrong
                       ("a", "zzz")])  # unknown end: unscorable
    links = evaluate(predicted, tiny_gold())["links"]
    assert (links["correct"], links["acceptable"], links["reversed"], links["wrong"],
            links["unscorable"]) == (1, 2, 1, 1, 1)
    assert links["precision"] == 0.6  # (1 correct + 2 acceptable) / 5 scored
    assert links["overall_precision"] == 0.5  # the same 3 / all 6 predicted
    assert links["unscorable_links"] == [["a", "zzz"]]
    assert links["recall"] == 0.5 and links["missed"] == [["b", "c"]]
    assert links["reversed_links"] == [["c", "b"]] and links["wrong_links"] == [["d", "a"]]


def test_links_to_unknown_concepts_lower_overall_precision():
    """One right link and three invented ones: precision alone would say 1.0."""
    predicted = graph(["a", "b", "x", "y"],
                      [("a", "b"), ("a", "x"), ("x", "y"), ("y", "b"), ("a", "x")])
    links = evaluate(predicted, tiny_gold())["links"]
    assert links["precision"] == 1.0
    assert links["unscorable"] == 3  # the repeated link counts once
    assert links["overall_precision"] == 0.25
    assert links["recall"] == 0.5
    assert (links["f1"], links["overall_f1"]) == (0.667, 0.333)


def test_only_unknown_links_score_zero_overall():
    links = evaluate(graph(["a", "x"], [("a", "x")]), tiny_gold())["links"]
    assert links["precision"] is None and links["overall_precision"] == 0.0


def test_optional_concepts_are_right_but_not_required():
    concepts = evaluate(graph(["a", "extra idea", "unrelated"]), tiny_gold())["concepts"]
    assert concepts["precision"] == round(2 / 3, 3)  # a and extra are right, unrelated is not
    assert concepts["recall"] == 0.25  # only a of 4 required
    assert concepts["unmatched_predictions"] == ["unrelated"]


def test_duplicate_concepts_count_once():
    predicted = graph(["a", "A", "b"])
    predicted["concepts"][1]["concept_id"] = "a-2"
    concepts = evaluate(predicted, tiny_gold())["concepts"]
    assert concepts["duplicates"] == ["A"] and concepts["matched_required"] == 2


def test_reachable_recall_separates_missing_concepts_from_missing_links():
    links = evaluate(graph(["a", "b"]), tiny_gold())["links"]
    assert links["recall"] == 0.0
    assert links["reachable_required"] == 1 and links["reachable_recall"] == 0.0


def test_order_violation_when_dependent_comes_first():
    report = evaluate(graph(["a", "b", "c"], order=["b", "a", "c"]), tiny_gold())
    assert report["order_violations"] == [["a", "b"]]


def test_empty_graph_has_zero_recall():
    report = evaluate({"concepts": [], "edges": [], "learning_order": []}, tiny_gold())
    assert report["concepts"]["recall"] == 0.0 and report["concepts"]["precision"] is None
    assert report["links"]["recall"] == 0.0


def test_summary_is_micro_averaged():
    gold = tiny_gold()
    total = summarize([evaluate(graph(["a", "b"], [("a", "b")]), gold),
                       evaluate(graph(["a", "b", "c", "d"], [("a", "b"), ("b", "c")]), gold)])
    assert total["concept_recall"] == 0.75  # 6 of 8 required
    assert total["link_recall"] == 0.75  # 3 of 4 required
    assert total["link_overall_precision"] == total["link_precision"] == 1.0


def test_summary_overall_precision_counts_every_predicted_link():
    gold = tiny_gold()
    total = summarize([evaluate(graph(["a", "b"], [("a", "b")]), gold),
                       evaluate(graph(["a", "x", "y"], [("a", "x"), ("x", "y")]), gold)])
    assert total["link_precision"] == 1.0
    assert total["link_overall_precision"] == 0.333  # 1 of 3, not the average of 1.0 and 0.0
    assert total["link_overall_f1"] == 0.286


def test_week2_recorded_graph_baseline():
    """The recorded Week 2 Qwen run: shallow links, as observed by hand."""
    gold = load_gold(FIXTURES / "concept_eval" / "sample_concept_paper.gold.json")
    report = evaluate(json.loads(WEEK2_GRAPH.read_text(encoding="utf-8")), gold)
    assert report["concepts"]["recall"] == 0.6 and report["concepts"]["precision"] == 1.0
    assert report["links"]["correct"] == 1 and report["links"]["recall"] == 0.167
    assert "gradient-descent" in report["concepts"]["missed"]
