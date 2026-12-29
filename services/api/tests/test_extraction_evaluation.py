"""Extraction evaluation: answer keys and scoring (#23). No model or database needed."""

from pathlib import Path

import pytest
from app.concepts.grounding import normalize
from app.extraction.evaluation import GoldExtraction, evaluate, load_gold, summarize
from app.services.pdf_extractor import extract_pdf
from pydantic import ValidationError

FIXTURES = Path(__file__).parent / "fixtures"
GOLD_FILES = sorted((FIXTURES / "extraction_eval").glob("*.gold.json"))
CHECK_FILES = sorted((FIXTURES / "extraction_eval" / "check").glob("*.gold.json"))  # Week 6, #28
FINAL_FILES = sorted((FIXTURES / "extraction_eval" / "final").glob("*.gold.json"))  # Week 7, #33
ALL_FIELDS = {"task", "model", "dataset", "accuracy", "optimizer"}


def answer(value, **extra):
    return {"value": value, "page": 1, "evidence": "quote", **extra}


def key(**changes):
    data = {
        "paper": "x.pdf", "title": "x", "labelled_by": "test", "labelled_on": "2026-12-25",
        "paper_answers": {"task": answer("image classification", match="contains")},
        "experiments": [
            {"model": answer("Alpha"), "dataset": answer("Set X"), "accuracy": answer("91.2%")},
            {"model": answer("Beta"), "dataset": answer("Set X"), "accuracy": answer("85.0%")},
        ],
        "absent": {"optimizer": "never named"},
        "ignored": {"year": "unclear"},
    }
    return GoldExtraction.model_validate({**data, **changes})


def saved(**values):
    """model='A' is paper level, exp1_model='A' is a row; None = not reported, ... = review."""
    fields = []
    for name, value in values.items():
        field_id = name.replace("_", ".") if name.startswith("exp") else name
        status = {None: "not_reported", ...: "needs_review"}.get(value, "reported")
        fields.append({"field_id": field_id, "status": status,
                       "value": value if status == "reported" else None})
    return {"fields": fields}


PERFECT = {"task": "image classification", "optimizer": None,
           "exp1_model": "Alpha", "exp1_dataset": "Set X", "exp1_accuracy": "91.2%",
           "exp2_model": "Beta", "exp2_dataset": "Set X", "exp2_accuracy": "85.0%"}


def total(report):
    return tuple(report["total"][k] for k in ("correct", "wrong", "missed"))


# --- answer keys -----------------------------------------------------------

@pytest.mark.parametrize("path", GOLD_FILES + CHECK_FILES + FINAL_FILES, ids=lambda p: p.name)
def test_answer_key_is_supported_by_its_paper(path):
    """Every quote is on the stated page and contains the value it proves."""
    gold = load_gold(path)
    assert gold.field_ids() == ALL_FIELDS
    pages = {p["page_number"]: normalize(p["text"])[0]
             for p in extract_pdf((FIXTURES / gold.paper).read_bytes())["pages"]}
    for part in [gold.paper_answers, *gold.experiments]:
        for field_id, item in part.items():
            quote = normalize(item.evidence)[0]
            assert quote in pages[item.page], (field_id, item.evidence)
            assert normalize(item.value)[0] in quote, (field_id, item.value)


def test_answer_keys_cover_papers_with_and_without_experiments():
    golds = [load_gold(path) for path in GOLD_FILES]
    assert len(golds) == 5
    assert sorted(len(g.experiments) for g in golds) == [0, 0, 2, 3, 3]


@pytest.mark.parametrize("change", [
    {"absent": {"model": "in two parts"}},
    {"experiments": [{}]},
    {"paper_answers": {"task": {"value": "no evidence", "page": 1}}},
])
def test_broken_answer_key_is_rejected(change):
    with pytest.raises(ValidationError):
        key(**change)


# --- scoring ---------------------------------------------------------------

def test_perfect_extraction():
    report = evaluate(saved(**PERFECT), key())
    assert total(report) == (7, 0, 0)
    assert report["total"]["precision"] == report["total"]["recall"] == 1.0
    assert report["total"]["f1"] == 1.0
    assert report["experiments"] == {"expected": 2, "predicted": 2, "complete": 2}
    assert report["absent"] == {"expected": 1, "correct": 1}


def test_known_numbers():
    """5 correct, 1 wrong, 2 missed -> P 5/6, R 5/7, F1 10/13."""
    report = evaluate(saved(**{**PERFECT, "exp2_model": None, "exp2_accuracy": "99.9%"}), key())
    assert total(report) == (5, 1, 2)
    assert report["total"]["precision"] == 0.833
    assert report["total"]["recall"] == 0.714
    assert report["total"]["f1"] == 0.769
    assert report["fields"]["model"]["recall"] == 0.5
    assert report["experiments"]["complete"] == 1


def test_row_order_does_not_matter():
    swapped = {k.replace("exp1", "tmp").replace("exp2", "exp1").replace("tmp", "exp2"): v
               for k, v in PERFECT.items()}
    assert total(evaluate(saved(**swapped), key())) == (7, 0, 0)


def test_right_numbers_linked_to_the_wrong_models_are_wrong():
    mixed = {**PERFECT, "exp1_accuracy": "85.0%", "exp2_accuracy": "91.2%"}
    report = evaluate(saved(**mixed), key())
    assert total(report) == (5, 2, 2)
    assert report["experiments"]["complete"] == 0


def test_rows_are_paired_for_the_best_total():
    """A greedy pairing would give row 1 to Alpha and leave row 2 with nothing."""
    gold = key(experiments=[
        {"model": answer("Alpha"), "dataset": answer("Set X")},
        {"model": answer("Alpha"), "dataset": answer("Set Y")}])
    report = evaluate(saved(exp1_model="Alpha", exp1_dataset=None,
                            exp2_model="Alpha", exp2_dataset="Set X"), gold)
    assert report["fields"]["model"]["correct"] == 2
    assert report["fields"]["dataset"]["correct"] == 1


def test_extra_and_missing_rows():
    extra = {**PERFECT, "exp3_model": "GiantNet", "exp3_accuracy": "95.0%"}
    assert total(evaluate(saved(**extra), key())) == (7, 2, 0)
    one = {k: v for k, v in PERFECT.items() if not k.startswith("exp2")}
    assert total(evaluate(saved(**one), key())) == (4, 0, 3)
    assert total(evaluate(saved(), key())) == (0, 0, 7)


def test_value_for_an_absent_field_is_wrong():
    report = evaluate(saved(**{**PERFECT, "optimizer": "Adam"}), key())
    assert total(report) == (7, 1, 0)
    assert report["absent"]["correct"] == 0


def test_needs_review_is_missed_but_flagged():
    report = evaluate(saved(**{**PERFECT, "exp1_model": ..., "task": ...}), key())
    assert total(report) == (5, 0, 2)
    assert report["total"]["flagged"] == 2


def test_paper_level_answer_counts_for_every_row():
    values = {k: v for k, v in PERFECT.items() if not k.endswith("dataset")}
    assert total(evaluate(saved(**values, dataset="Set X"), key())) == (7, 0, 0)
    # Without rows it can only stand for one experiment.
    assert total(evaluate(saved(model="Alpha", dataset="Set X"), key())) == (2, 0, 5)


def test_whole_paper_value_repeated_in_rows_counts_once():
    values = {k: v for k, v in PERFECT.items() if k != "task"}
    repeated = saved(**values, exp1_task="image classification",
                     exp2_task="image classification")
    assert total(evaluate(repeated, key())) == (7, 0, 0)


@pytest.mark.parametrize("value, field, right", [
    ("the Set-X dataset", "dataset", True),
    ("Set X and Set Y", "dataset", False),
    ("91.2 %", "accuracy", True),
    ("91.2% accuracy", "accuracy", True),
    ("9.12%", "accuracy", False),
    ("91%", "accuracy", False),
])
def test_value_spelling(value, field, right):
    report = evaluate(saved(**{**PERFECT, f"exp1_{field}": value}), key())
    assert report["fields"][field]["correct"] == (2 if right else 1)


def test_ignored_and_unknown_fields():
    assert total(evaluate(saved(**PERFECT, year="2026"), key())) == (7, 0, 0)
    with pytest.raises(ValueError, match="colour"):
        evaluate(saved(**PERFECT, colour="red"), key())


def test_summary_adds_up_the_values_of_all_papers():
    good = evaluate(saved(**PERFECT), key())
    empty = evaluate(saved(), key())
    result = summarize([good, empty])
    assert (result["papers"], total(result)) == (2, (7, 0, 7))
    assert result["total"]["precision"] == 1.0 and result["total"]["recall"] == 0.5
    assert result["fields"]["model"]["f1"] == 0.667
    assert result["experiments"] == {"expected": 4, "predicted": 2, "complete": 2}


def test_paper_with_nothing_to_find_has_no_recall():
    gold = key(paper_answers={}, experiments=[], absent={"model": "survey"})
    assert evaluate(saved(model=None), gold)["total"]["f1"] is None
    assert evaluate(saved(model="GiantNet"), gold)["total"]["precision"] == 0.0
