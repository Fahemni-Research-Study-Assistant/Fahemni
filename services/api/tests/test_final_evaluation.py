"""Final evaluation: the lock, and how failures are counted (#33). No model or database."""

import copy
import json

import pytest
from app.concepts import evaluation as concept_scoring
from app.concepts.grounding import normalize
from app.extraction import evaluation as extraction_scoring
from app.extraction.final_evaluation import (
    API_ROOT,
    FIXTURES,
    KINDS,
    REAL,
    REAL_FOLDER,
    batch_result,
    describe,
    differences,
    key_files,
    missing_real_papers,
    real_sources,
    score_papers,
)
from app.services.pdf_extractor import extract_pdf

LOCK = API_ROOT.parents[1] / "evaluation" / "week7-final" / "lock.json"


def test_unseen_papers_match_the_lock():
    """Only the papers and keys: the code may change later, and `run` checks it itself."""
    assert json.loads(LOCK.read_text(encoding="utf-8"))["papers"] == describe()["papers"]


def test_unseen_papers_match_their_generator():
    from fixtures.make_week7_final_papers import CONCEPTS, EXTRACTION

    for name, (_, pages, _) in {**EXTRACTION, **CONCEPTS}.items():
        extracted = extract_pdf((FIXTURES / f"{name}.pdf").read_bytes())["pages"]
        assert [normalize(p["text"])[0] for p in extracted] == [normalize(t)[0] for t in pages]
    invented = [name for name, paper in describe()["papers"].items() if paper["kind"] != REAL]
    assert sorted(invented) == sorted(f"{n}.pdf" for n in {**EXTRACTION, **CONCEPTS})


def test_every_real_paper_has_a_source_and_a_key():
    keys = [extraction_scoring.load_gold(path) for path in key_files(REAL)]
    assert len(keys) == 5
    assert {k.paper: k.title for k in keys} == {
        name: source["title"] for name, source in real_sources().items()}
    assert all(k.field_ids() == {"task", "model", "dataset", "accuracy", "optimizer"} for k in keys)
    assert all(s["license"] == "CC BY 4.0" and s["authors"] for s in real_sources().values())


@pytest.mark.skipif(bool(missing_real_papers()), reason="the real papers are not in the repository")
@pytest.mark.parametrize("path", key_files(REAL), ids=lambda p: p.name)
def test_keys_of_real_papers_are_supported_by_the_papers(path):
    key = extraction_scoring.load_gold(path)
    pages = {p["page_number"]: normalize(p["text"])[0]
             for p in extract_pdf((REAL_FOLDER / key.paper).read_bytes())["pages"]}
    for part in [key.paper_answers, *key.experiments]:
        for field_id, item in part.items():
            quote = normalize(item.evidence)[0]
            assert quote in pages[item.page], (field_id, item.evidence)
            assert normalize(item.value)[0] in quote, (field_id, item.value)


def test_a_missing_or_different_real_paper_is_found(tmp_path):
    assert len(missing_real_papers(tmp_path)) == 5
    (tmp_path / "2411.10713v1.pdf").write_bytes(b"another file")
    assert len(missing_real_papers(tmp_path)) == 5


def test_unseen_papers_are_new():
    def titles(folder):
        return {json.loads(p.read_text(encoding="utf-8"))["title"] for p in folder}

    old = titles(p for kind in KINDS for p in (FIXTURES / f"{kind}_eval").rglob("*.gold.json")
                 if p.parent.name != "final")
    new = titles(p for kind in KINDS for p in key_files(kind))
    assert len(new) == 13 and not new & old


@pytest.mark.parametrize("part,name,change", [
    ("papers", "final_xray_paper.pdf", {"key_sha256": "other"}),
    ("code", "app/extraction/prompt.py", "other"),
    ("code", "app/concepts/links.py", "other"),
])
def test_a_change_after_the_lock_is_found(part, name, change):
    now = describe()
    locked = copy.deepcopy(now)
    assert differences(locked, now) == []
    now[part][name] = change
    assert differences(locked, now) == [name]
    del now[part][name]
    assert differences(locked, now) == [name]


def test_changed_settings_are_found():
    now = describe()
    assert differences({**now, "settings": {"OLLAMA_MODEL": "bigger"}}, now) == ["settings"]


def test_failed_extraction_counts_as_everything_missed():
    keys = {k.paper: k for k in map(extraction_scoring.load_gold, key_files("extraction"))}

    def build(name):
        raise TimeoutError("no answer")

    name = "final_fraud_paper.pdf"
    reports, failed = score_papers(
        [name], build, lambda n, found: extraction_scoring.evaluate(found, keys[n]),
        {"fields": []}, (TimeoutError,))
    assert failed == {name: "TimeoutError: no answer"}
    total = extraction_scoring.summarize(reports)
    assert (total["total"]["correct"], total["total"]["missed"]) == (0, 6)
    assert total["total"]["recall"] == 0
    assert total["absent"] == {"expected": 1, "correct": 0}


def test_failed_map_counts_as_everything_missed():
    keys = {k.paper: k for k in map(concept_scoring.load_gold, key_files("concept"))}
    perfect = {k.paper: {
        "concepts": [{"concept_id": c.id, "label": c.label} for c in k.concepts],
        "edges": [{"prerequisite_id": x.prerequisite, "dependent_id": x.dependent}
                  for x in k.links]} for k in keys.values()}

    def build(name):
        if name == "final_music_paper.pdf":
            raise ValueError("not JSON")
        return perfect[name]

    reports, failed = score_papers(
        list(keys), build, lambda n, found: concept_scoring.evaluate(found, keys[n]),
        {"concepts": [], "edges": []}, (ValueError,))
    total = concept_scoring.summarize(reports)
    assert list(failed) == ["final_music_paper.pdf"]
    assert total["link_overall_precision"] == 1.0
    assert total["link_recall"] == round(29 / 35, 3)  # the 6 links of the failed paper


def test_an_unexpected_error_is_not_hidden():
    with pytest.raises(KeyError):
        score_papers(["x"], lambda name: {}["bug"], None, {}, (ValueError,))


def test_batch_counts_are_reported_as_they_are():
    batch = {"papers": 60, "finished": 48, "failed": 11, "problems": [],
             "unexpected_failures": {5: "no answer"}}
    found = batch_result(batch)
    assert (found["attempted"], found["successful"], found["failed"]) == (60, 48, 11)
    assert found["not_accounted_for"] == 1
    assert found["target_attempted"] and not found["target_successful"]
    assert found["unexpected_failures"] == {5: "no answer"}
