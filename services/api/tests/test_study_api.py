"""Real PostgreSQL API coverage for issue #9, including rejected cross-paper writes."""

from copy import deepcopy
from uuid import uuid4

import pytest
from app.models import Paper, Passage
from app.services import study_store
from app.study_models import ConceptEvidence, JargonEntry, SavedConcept
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError


@pytest.fixture
def sources(db):
    rows = []
    for name in ("first", "second"):
        paper = Paper(filename=f"{name}.pdf", page_count=2)
        db.add(paper)
        db.flush()
        passage = Passage(
            paper_id=paper.paper_id,
            passage_number=1,
            page_number=1,
            source_id=f"{paper.paper_id}:p1",
            text="A gradient points toward increasing loss. Derivatives describe change.",
        )
        db.add(passage)
        db.flush()
        rows.append((paper, passage))
    # Commit the fixture's savepoint so rejected requests can roll back their
    # own transactions without removing the papers used by the next request.
    db.commit()
    return rows


def base(sources, index=0):
    return f"/papers/{sources[index][0].paper_id}"


def concept(sources, key="gradient", index=0):
    paper, passage = sources[index]
    return {
        "concept_id": key,
        "label": key.title(),
        "explanation": "This concept explains how the loss changes.",
        "explanation_origin": "additional_background",
        "relevance": "It is needed to understand training.",
        "relevance_score": 0.8,
        "evidence": [
            {
                "paper_id": str(paper.paper_id),
                "passage_id": str(passage.passage_id),
                "page": 1,
                "quote": "A gradient points toward increasing loss.",
            }
        ],
    }


def graph(sources, version="1.1"):
    concepts = [concept(sources, "derivative"), concept(sources)]
    result = {
        "schema_version": version,
        "paper_id": str(sources[0][0].paper_id),
        "concepts": concepts,
        "edges": [{"prerequisite_id": "derivative", "dependent_id": "gradient"}],
        "learning_order": ["derivative", "gradient"],
    }
    if version == "1.1":
        result.update(model="synthetic-test-model", warnings=["Synthetic data."])
    else:
        for item in concepts:
            item.pop("relevance_score")
    return result


@pytest.mark.parametrize("kind", ["notes", "jargon"])
def test_source_record_full_crud(client, sources, kind):
    passage_id = str(sources[0][1].passage_id)
    payload = (
        {"text": "My note", "passage_id": passage_id}
        if kind == "notes"
        else {
            "term": "gradient",
            "definition": "Direction of increasing loss",
            "passage_id": passage_id,
        }
    )
    url = base(sources) + "/" + kind
    response = client.post(url, json=payload)
    assert response.status_code == 201, response.text
    row = response.json()
    record_id = row["note_id" if kind == "notes" else "jargon_id"]
    detail = url + "/" + record_id
    assert row["source_id"] == sources[0][1].source_id
    assert row["page_number"] == 1
    assert client.get(detail).json() == row
    assert client.get(url).json() == [row]
    assert client.get(url + "?offset=1&limit=1").json() == []
    changed = dict(payload)
    changed["text" if kind == "notes" else "definition"] = "Updated study text"
    assert client.put(detail, json=changed).status_code == 200
    assert (
        client.get(detail).json()["text" if kind == "notes" else "definition"]
        == "Updated study text"
    )
    assert client.delete(detail).status_code == 204
    assert client.get(detail).status_code == 404
    assert client.get(url).json() == []


def test_paper_level_and_page_level_notes(client, sources):
    url = base(sources) + "/notes"
    assert client.post(url, json={"text": "Whole paper"}).json()["passage_id"] is None
    assert (
        client.post(url, json={"text": "Second page", "page_number": 2}).json()["page_number"] == 2
    )


@pytest.mark.parametrize(
    "kind,payload",
    [
        ("notes", {"text": " "}),
        ("notes", {"text": "note", "page_number": 3}),
        ("notes", {"text": "note", "page_number": True}),
        ("notes", {"text": "note", "paper_id": str(uuid4())}),
        ("jargon", {"term": "x", "definition": ""}),
        ("jargon", {"term": "x", "definition": "Definition", "explanation_origin": "paper"}),
        ("jargon", {"term": "x", "definition": "Definition", "quote": "Unsupported"}),
    ],
)
def test_invalid_source_record_inputs(client, sources, kind, payload):
    assert client.post(base(sources) + "/" + kind, json=payload).status_code == 422


@pytest.mark.parametrize("kind", ["notes", "jargon"])
def test_wrong_paper_and_wrong_page_rejected(client, sources, kind):
    payload = {"text": "note"} if kind == "notes" else {"term": "x", "definition": "definition"}
    url = base(sources) + "/" + kind
    assert (
        client.post(url, json={**payload, "passage_id": str(sources[1][1].passage_id)}).status_code
        == 422
    )
    assert (
        client.post(
            url, json={**payload, "passage_id": str(sources[0][1].passage_id), "page_number": 2}
        ).status_code
        == 422
    )
    assert client.get(url).json() == []


def test_jargon_quote_validation(client, sources):
    url = base(sources) + "/jargon"
    payload = {
        "term": "gradient",
        "definition": "Direction",
        "explanation_origin": "paper",
        "passage_id": str(sources[0][1].passage_id),
        "quote": "Invented quotation",
    }
    assert client.post(url, json=payload).status_code == 422
    payload["quote"] = "A gradient points toward increasing loss."
    assert client.post(url, json=payload).status_code == 201


def test_concept_crud_and_known_marker(client, sources, db):
    url = base(sources) + "/concepts"
    payload = concept(sources)
    created = client.post(url, json=payload)
    assert created.status_code == 201, created.text
    row = created.json()
    detail = url + "/gradient"
    assert row["is_known"] is False
    assert client.get(detail).json() == row
    assert client.get(url).json() == [row]
    assert client.post(url, json=payload).status_code == 409
    assert client.put(detail + "/known", json={"is_known": True}).json()["is_known"] is True
    changed = {**payload, "explanation": "An edited explanation for this concept."}
    assert client.put(detail, json=changed).json()["is_known"] is True
    assert client.get(detail).json()["explanation"] == changed["explanation"]
    assert client.put(detail + "/known", json={"is_known": False}).json()["is_known"] is False
    assert client.put(detail + "/known", json={"is_known": "yes"}).status_code == 422
    assert client.put(detail, json={**payload, "concept_id": "different"}).status_code == 422
    assert client.delete(detail).status_code == 204
    assert client.get(detail).status_code == 404
    assert db.scalars(
        select(ConceptEvidence).where(ConceptEvidence.concept_record_id == row["record_id"])
    ).all() == []


@pytest.mark.parametrize(
    "problem",
    ["other_paper", "other_passage", "wrong_page", "bad_quote", "no_evidence", "bad_score"],
)
def test_bad_concept_sources_rejected(client, sources, problem):
    payload = concept(sources)
    if problem == "other_paper":
        payload["evidence"][0]["paper_id"] = str(sources[1][0].paper_id)
    if problem == "other_passage":
        payload["evidence"][0]["passage_id"] = str(sources[1][1].passage_id)
    if problem == "wrong_page":
        payload["evidence"][0]["page"] = 2
    if problem == "bad_quote":
        payload["evidence"][0]["quote"] = "Made up quotation"
    if problem == "no_evidence":
        payload["evidence"] = []
    if problem == "bad_score":
        payload["relevance_score"] = 2
    url = base(sources) + "/concepts"
    assert client.post(url, json=payload).status_code == 422
    assert client.get(url).json() == []


@pytest.mark.parametrize("kind", ["notes", "jargon", "concepts"])
def test_all_record_actions_are_paper_scoped(client, sources, kind):
    payload = (
        {"text": "note"}
        if kind == "notes"
        else {"term": "term", "definition": "definition"}
        if kind == "jargon"
        else concept(sources)
    )
    row = client.post(base(sources) + "/" + kind, json=payload).json()
    key = (
        row["note_id"]
        if kind == "notes"
        else row["jargon_id"]
        if kind == "jargon"
        else row["concept_id"]
    )
    detail = base(sources, 1) + "/" + kind + "/" + key
    assert client.get(detail).status_code == 404
    assert client.put(detail, json=payload).status_code == 404
    assert client.delete(detail).status_code == 404
    assert client.get(base(sources, 1) + "/" + kind).json() == []


@pytest.mark.parametrize("version", ["1.0", "1.1"])
def test_graph_roundtrip_and_known_preservation(client, sources, version):
    url = base(sources) + "/saved-concept-graph"
    payload = graph(sources, version)
    assert client.put(url, json=payload).status_code == 200
    assert client.get(url).json() == payload
    known_url = base(sources) + "/concepts/gradient/known"
    client.put(known_url, json={"is_known": True})
    assert client.put(url, json=payload).status_code == 200
    assert client.get(base(sources) + "/concepts/gradient").json()["is_known"] is True
    # Explicit full replacement removes absent concepts and their evidence.
    payload["concepts"] = [payload["concepts"][1]]
    payload["edges"] = []
    payload["learning_order"] = ["gradient"]
    assert client.put(url, json=payload).status_code == 200
    assert client.get(base(sources) + "/concepts/derivative").status_code == 404


@pytest.mark.parametrize(
    "problem",
    [
        "cycle",
        "unknown_edge",
        "duplicate_concept",
        "duplicate_order",
        "other_graph_paper",
        "invalid_second_source",
        "missing_model",
    ],
)
def test_invalid_graph_save_is_atomic(client, sources, problem):
    url = base(sources) + "/saved-concept-graph"
    original = graph(sources)
    assert client.put(url, json=original).status_code == 200
    bad = deepcopy(original)
    if problem == "cycle":
        bad["edges"].append({"prerequisite_id": "gradient", "dependent_id": "derivative"})
    if problem == "unknown_edge":
        bad["edges"][0]["prerequisite_id"] = "unknown"
    if problem == "duplicate_concept":
        bad["concepts"].append(bad["concepts"][0])
    if problem == "duplicate_order":
        bad["learning_order"] = ["gradient", "gradient"]
    if problem == "other_graph_paper":
        bad["paper_id"] = str(sources[1][0].paper_id)
    if problem == "invalid_second_source":
        bad["concepts"][0]["explanation"] = "This edit must never be saved."
        bad["concepts"][1]["evidence"][0]["quote"] = "Invented evidence"
    if problem == "missing_model":
        bad.pop("model")
    assert client.put(url, json=bad).status_code == 422
    assert client.get(url).json() == original


def test_individual_changes_keep_graph_coherent(client, sources):
    url = base(sources)
    client.put(url + "/saved-concept-graph", json=graph(sources))
    extra = concept(sources, "loss")
    assert client.post(url + "/concepts", json=extra).status_code == 201
    assert client.get(url + "/saved-concept-graph").json()["learning_order"] == [
        "derivative",
        "gradient",
        "loss",
    ]
    assert client.delete(url + "/concepts/derivative").status_code == 204
    saved = client.get(url + "/saved-concept-graph").json()
    assert saved["edges"] == []
    assert saved["learning_order"] == ["gradient", "loss"]
    no_score = concept(sources, "plain")
    no_score.pop("relevance_score")
    assert client.post(url + "/concepts", json=no_score).status_code == 201
    assert client.get(url + "/saved-concept-graph").json()["schema_version"] == "1.0"
    for key in ["gradient", "loss", "plain"]:
        client.delete(url + "/concepts/" + key)
    assert client.get(url + "/saved-concept-graph").status_code == 404


@pytest.mark.parametrize("kind", ["notes", "jargon", "concepts", "saved-concept-graph"])
def test_nonexistent_paper_returns_404(client, kind):
    assert client.get(f"/papers/{uuid4()}/{kind}").status_code == 404


@pytest.mark.parametrize("model", [JargonEntry, ConceptEvidence])
def test_database_rejects_cross_paper_sources(db, sources, model):
    first, second = sources[0][0], sources[1][1]
    if model is JargonEntry:
        row = model(
            paper_id=first.paper_id,
            passage_id=second.passage_id,
            term="term",
            definition="definition",
            explanation_origin="additional_background",
        )
    else:
        saved = SavedConcept(
            paper_id=first.paper_id,
            concept_id="test",
            label="Test",
            explanation="Explanation",
            explanation_origin="paper",
            relevance="Relevant",
        )
        db.add(saved)
        db.flush()
        row = model(
            paper_id=first.paper_id,
            concept_record_id=saved.record_id,
            passage_id=second.passage_id,
            page_number=1,
            quote="quote",
        )
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.add(row)
        db.flush()
    assert error.value.orig.sqlstate == "23503"


def test_database_failure_returns_safe_503(client, sources, monkeypatch):
    def unavailable(*args, **kwargs):
        raise OperationalError("SELECT", {}, RuntimeError("private connection details"))

    monkeypatch.setattr(study_store, "require_paper", unavailable)
    response = client.get(base(sources) + "/notes")
    assert response.status_code == 503
    assert "private" not in response.text


def test_mid_graph_database_failure_rolls_back_every_change(client, sources, monkeypatch):
    url = base(sources) + "/saved-concept-graph"
    original = graph(sources)
    assert client.put(url, json=original).status_code == 200
    changed = deepcopy(original)
    changed["concepts"][0]["explanation"] = "This edit must be rolled back completely."
    real_write = study_store.write_concept
    calls = 0

    def fail_second(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OperationalError("UPDATE", {}, RuntimeError("simulated outage"))
        return real_write(*args, **kwargs)

    with monkeypatch.context() as context:
        context.setattr(study_store, "write_concept", fail_second)
        assert client.put(url, json=changed).status_code == 503
    assert client.get(url).json() == original
