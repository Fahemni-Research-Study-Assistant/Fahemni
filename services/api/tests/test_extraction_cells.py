"""Filling the comparison table with small questions (extraction-v7). No model or database."""

import json
import re

import numpy as np
import pytest
from app.extraction import cells
from app.extraction.builder import ExtractionError
from app.extraction.cells import Library, build_cells, check, split_paper
from app.llm.ollama import LLMError, LLMUnavailableError

TABLE = [{"field_id": "model", "description": "The model"},
         {"field_id": "score", "description": "The reported accuracy"},
         {"field_id": "weakness", "description": "Limitations stated by the authors"}]
KINDS = {"model": ("name", True), "score": ("number", True), "weakness": ("text", False)}


@pytest.fixture(autouse=True)
def forget_sorted_columns():
    cells._SORTED.clear()


def paper(*pages):
    return {"paper_id": "p", "passages": [
        {"passage_id": f"id{i}", "page_number": i, "text": text} for i, text in enumerate(pages, 1)]}


def embed(texts):
    """Meaning as shared letters; enough to rank."""
    return np.array([[t.lower().count(c) for c in "abcdefghijklmnopqrstuvwxyz"] for t in texts], float)


class Model:
    """Answers each kind of question; `cell` maps a column to its replies, in order."""

    model_name = "fake"

    def __init__(self, rows=(), cell=None, fits=True, own=None, final=None, kinds=KINDS):
        self.rows, self.cell, self.fits = list(rows), cell or {}, fits
        self.own, self.final, self.kinds, self.calls = own, final, kinds, []

    def chat_json(self, system, user, schema, *, num_predict=None):
        self.calls.append((system, user))
        assert num_predict and num_predict <= 1500  # an endless reply once took 470 seconds
        if system == cells.SORT:
            names = re.findall(r"^(c\d+) = ([^:]+):", user, re.M)
            return {key: dict(zip(("kind", "per_result"), self.kinds[name.replace(" ", "_")], strict=True))
                    for key, name in names}
        if system == cells.ROWS:
            return {"rows": [{f"c{i}": {"v": v, "s": find(user, s)} for i, (v, s) in enumerate(row, 1)}
                             for row in self.rows]}
        if system == cells.OWN:
            return {"own": self.own}
        if system == cells.FINAL:
            return {f"n{i}": kind for i, kind in enumerate(self.final, 1)}
        if system == cells.FITS:
            good = self.fits(user) if callable(self.fits) else self.fits
            return {"describes": "x", "verdict": "answers" if good else "wrong_kind"}
        column = re.search(r"\nColumn: ([^:]+):", user)[1].replace(" ", "_")
        replies = self.cell.get(column) or [None]
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        if reply is None:
            return {"found": False, "value": "", "sentences": []}
        return {"found": True, "value": reply[0], "sentences": [find(user, reply[1])]}


def find(user, words):
    """The number of the sentence that contains `words` (99 if there is none)."""
    found = re.search(rf"^\[(\d+)\][^\n]*{re.escape(words)}", user, re.M)
    return int(found[1]) if found else 99


def result(extraction):
    return {f["field_id"]: f.get("value") or f["status"] for f in extraction["fields"]}


def lines_of(*sentences):
    return [cells.Line({"passage_id": "a", "page_number": 1}, s) for s in sentences]


# --- the paper


def test_the_references_are_not_read_but_the_appendix_is():
    chunks = split_paper(paper("We test drugs.", "It works.\nReferences\nSmith reports 99%.",
                               "Jones reports 98%.", "Appendix A\nThe dose was 5 mg.")["passages"])
    text = " ".join(line.text for c in chunks for line in c)
    assert "It works." in text and "The dose was 5 mg." in text
    assert "99%" not in text and "98%" not in text


def test_a_reference_list_without_a_heading_is_recognized():
    entry = "[1] A. Smith, B. C. Jones, D. King, Nature 12, 34 (2019). "
    text = " ".join(line.text for c in split_paper(
        paper("We test drugs.", "It works.", "Final words.", entry * 12)["passages"]) for line in c)
    assert "Nature" not in text and "Final words." in text


def test_a_long_paper_is_read_in_parts_and_the_second_search_reads_others():
    pages = [f"Page {i} talks about subject{i}. " * 60 for i in range(40)]
    library = Library(split_paper(paper(*pages)["passages"]), embed)
    first = library.pick("subject7")
    second = library.pick("subject7", frozenset(first))
    assert not library.whole and first and second and not set(first) & set(second)
    for picked in (first, second):
        assert len(library.numbered(picked)[0]) <= cells.MAX_TEXT + 500


def test_a_short_paper_is_read_whole_without_embeddings():
    def fail(texts):
        raise AssertionError("not needed")

    assert Library(split_paper(paper("One. Two.")["passages"]), fail).pick("x") == [0]


# --- checks


@pytest.mark.parametrize("kind, value, sentence", [
    ("number", "91.2%", "Net reaches 91.2% accuracy."),
    ("number", "88.72%", "Net 0.8872 0.886"),  # the same number in the paper's own form
    ("name", "accuracy", "We report the accu- racy here."),  # broken at the end of a line
    ("text", "only thirty patients from one hospital took part", "A limitation is that only thirty "
     "patients took part, all from one hospital."),
])
def test_a_supported_value_is_accepted(kind, value, sentence):
    assert check(kind, value, [1], lines_of(sentence)).problem is None


@pytest.mark.parametrize("kind, value, sentence", [
    ("number", "1.2%", "Net reaches 91.2% accuracy."),
    ("name", "Adam", "We train with momentum."),
    ("text", "only 30 patients took part in it", "Only 80 patients took part in it."),
    ("text", "the drug cures every known disease completely", "We thank the hospital for its help."),
])
def test_an_unsupported_value_is_doubtful(kind, value, sentence):
    assert check(kind, value, [1], lines_of(sentence)).problem


def test_the_right_sentence_is_used_if_the_model_points_beside_it():
    found = check("number", "91.2%", [1], lines_of("We test nets.", "Net reaches 91.2%.", "Good."))
    assert found.problem is None and [x.text for x in found.lines] == ["Net reaches 91.2%."]


# --- the table


def test_results_become_rows_and_the_rest_describes_the_paper():
    text = "NetA reaches 91.2% accuracy. NetB reaches 85.0% accuracy. Only English texts were tested."
    model = Model(rows=[[("NetA", "NetA"), ("91.2%", "NetA")], [("NetB", "NetB"), ("85.0%", "NetB")]],
                  cell={"weakness": [("Only English texts were tested", "Only English")]})
    extraction, warnings = build_cells(paper(text), TABLE, model)
    assert result(extraction) == {
        "exp1.model": "NetA", "exp1.score": "91.2%", "exp2.model": "NetB", "exp2.score": "85.0%",
        "weakness": "Only English texts were tested"}
    assert warnings == [] and extraction["prompt_version"] == "extraction-v7"
    # Every quote is the paper's own text.
    assert all(e["quote"] in text for f in extraction["fields"] for e in f["evidence"])


def test_results_of_cited_papers_are_left_out():
    text = "Smith et al. [2] OldNet 70.1% Lee et al. [3] BigNet 80.2% Ours NetA 91.2%"
    rows = [[("OldNet", "OldNet"), ("70.1%", "OldNet")], [("BigNet", "BigNet"), ("80.2%", "BigNet")],
            [("NetA", "NetA"), ("91.2%", "NetA")]]
    extraction, _ = build_cells(paper(text), TABLE[:2], Model(rows=rows, own=[1, 3]))
    assert result(extraction) == {"model": "NetA", "score": "91.2%"}


def test_one_system_gets_its_final_number():
    text = "NetA has 99.1% training accuracy. On the test set NetA reaches 91.2% accuracy."
    rows = [[("NetA", "training"), ("99.1%", "training")], [("NetA", "test set"), ("91.2%", "test set")]]
    extraction, _ = build_cells(paper(text), TABLE[:2], Model(rows=rows, final=["development", "overall"]))
    assert result(extraction) == {"model": "NetA", "score": "91.2%"}


def test_a_number_from_the_sentence_of_another_model_is_doubtful():
    text = "NetA is small. NetB reaches 85.0% accuracy. NetB is large."
    rows = [[("NetA", "NetA is"), ("85.0%", "85.0%")], [("NetB", "NetB is"), ("85.0%", "85.0%")]]
    extraction, _ = build_cells(paper(text), [*TABLE[:2]], Model(rows=rows))
    by_id = {f["field_id"]: f for f in extraction["fields"]}
    assert by_id["exp1.model"]["value"] == "NetA"
    # The same number for both: shown once for the paper, with its sentence.
    assert by_id["score"]["evidence"][0]["quote"] == "NetB reaches 85.0% accuracy."


def test_the_most_important_value_is_one_cell_and_not_a_row_for_each_number():
    columns = [TABLE[0], {"field_id": "score", "description": "The most important measured value"}]
    model = Model(cell={"model": [("NetA", "NetA")], "score": [("91.2%", "NetA")]})
    extraction, _ = build_cells(paper("NetA reaches 91.2% accuracy."), columns, model)
    assert result(extraction) == {"model": "NetA", "score": "91.2%"}
    assert not any(system == cells.ROWS for system, _ in model.calls)


# --- empty and doubtful cells


def test_an_answer_that_does_not_fit_the_column_needs_review():
    text = "NetA is very accurate and fast on all texts. We like it."
    model = Model(cell={"weakness": [("NetA is very accurate and fast on all texts", "NetA")]}, fits=False)
    field = build_cells(paper(text), TABLE[2:], model)[0]["fields"][0]
    assert field["status"] == "needs_review" and "value" not in field
    # The page reads the possible answer from this sentence (possibleAnswer in comparison.ts).
    assert field["reason"].startswith('Possible answer: "NetA is very accurate and fast on all texts". '
                                      "Please check it: ")


def test_results_of_another_quantity_need_review():
    text = "NetA has an error of 1.8 degrees. NetB has an error of 2.9 degrees."
    rows = [[("NetA", "NetA"), ("1.8 degrees", "NetA")], [("NetB", "NetB"), ("2.9 degrees", "NetB")]]
    extraction, _ = build_cells(paper(text), TABLE[:2], Model(rows=rows, fits=False))
    assert {f["status"] for f in extraction["fields"] if f["field_id"].endswith("score")} == {"needs_review"}


def test_a_text_finds_its_sentence_if_the_model_points_elsewhere():
    found = check("text", "few patients from one hospital took part in the study", [1], lines_of(
        "What went wrong?", "We thank all.", "Only few patients, all from one hospital, took part."))
    assert found.problem is None and found.lines[0].text.startswith("Only few")


def test_the_second_search_can_replace_a_refused_answer():
    text = "NetA is very accurate and fast on all texts. Only English texts were used in the tests."
    model = Model(cell={"weakness": [("NetA is very accurate and fast on all texts", "NetA"),
                                     ("Only English texts were used in the tests", "Only")]},
                  fits=lambda user: "Cell: Only" in user)
    field = build_cells(paper(text), TABLE[2:], model)[0]["fields"][0]
    assert field["value"] == "Only English texts were used in the tests"


def test_a_name_that_the_paper_never_writes_is_not_shown():
    columns = [{"field_id": "optimizer", "description": "The optimizer"}]
    model = Model(cell={"optimizer": [("SGD", "We"), None]}, kinds={"optimizer": ("name", False)})
    field = build_cells(paper("We train a net."), columns, model)[0]["fields"][0]
    assert field["status"] == "not_reported" and "whole paper was read" in field["reason"]


def test_one_bad_reply_leaves_one_cell_open():
    columns = [*TABLE[2:], {"field_id": "goal", "description": "The goal"}]
    model = Model(cell={"weakness": [LLMError("cut off")], "goal": [("We study small nets", "We study")]},
                  kinds={**KINDS, "goal": ("text", False)})
    extraction, warnings = build_cells(paper("We study small nets."), columns, model)
    assert result(extraction) == {"weakness": "needs_review", "goal": "We study small nets"}
    assert warnings


def test_a_missing_model_is_reported_to_the_worker():
    model = Model(cell={"weakness": [LLMUnavailableError("down")]})
    with pytest.raises(LLMUnavailableError):
        build_cells(paper("Text."), TABLE[2:], model)


@pytest.mark.parametrize("bad, columns", [
    (paper(" "), TABLE), (paper("Text."), []), (paper("Text."), TABLE * 3),
    ({"paper_id": "p", "passages": [{**paper("Text.")["passages"][0], "paper_id": "other"}]}, TABLE),
])
def test_unusable_input_is_refused(bad, columns):
    with pytest.raises(ExtractionError):
        build_cells(bad, columns, Model())


def test_the_columns_are_sorted_once_for_all_papers():
    model = Model(cell={"weakness": [None]})
    for _ in range(3):
        build_cells(paper("Text."), TABLE[2:], model)
    assert sum(system == cells.SORT for system, _ in model.calls) == 1


def test_the_result_fits_the_storage_contract():
    from uuid import uuid4

    from app.workflow_schemas import ExtractionWrite

    source = {"paper_id": str(uuid4()), "passages": [
        {"passage_id": str(uuid4()), "page_number": 1, "text": "NetA reaches 91.2% accuracy."}]}
    model = Model(rows=[[("NetA", "NetA"), ("91.2%", "NetA")]])
    extraction, _ = build_cells(source, TABLE, model)
    assert ExtractionWrite.model_validate(json.loads(json.dumps(extraction))).fields
