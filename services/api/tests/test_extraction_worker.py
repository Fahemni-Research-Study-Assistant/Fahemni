"""Batch extraction worker against the test database (model faked, no Redis).

Covers the Week 3 acceptance: several papers, linked experiment fields, one
failure does not stop the rest, automatic retry, checkpoint resume, and a
human correction of a saved result.
"""

from contextlib import contextmanager
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.extraction import dispatch, worker
from test_extraction_builder import as_reply
from app.extraction.builder import ExtractionError
from app.extraction.prompt import PROMPT_VERSION
from app.llm.ollama import LLMUnavailableError
from app.models import Job
from app.services.paper_store import save_extracted_paper
from app.workflow_models import WorkflowJob

FIELDS = [
    {"field_id": "model", "description": "Model evaluated"},
    {"field_id": "accuracy", "description": "Reported accuracy"},
    {"field_id": "optimizer", "description": "Training optimizer"},
]
TEXTS = {
    "alpha": "Model Alpha reaches 91.2% accuracy on Dataset X.\n"
             "Model Beta reaches 85.0% accuracy on Dataset Y.",
    "gamma": "Model Gamma reaches 77.5% accuracy on Dataset Z. We train with Adam.",
    "broken": "This paper makes the fake model fail.",
}


def reply_for(prompt: str) -> dict:
    return as_reply(_flat_reply(prompt)["fields"])


def _flat_reply(prompt: str) -> dict:
    if "Model Alpha" in prompt:
        return {"fields": [
            {"field_id": "model", "experiment": 1, "status": "reported", "value": "Model Alpha",
             "evidence": [{"passage_id": "P1", "quote": "Model Alpha reaches 91.2% accuracy"}]},
            {"field_id": "accuracy", "experiment": 1, "status": "reported", "value": "91.2%",
             "evidence": [{"passage_id": "P1", "quote": "Model Alpha reaches 91.2% accuracy"}]},
            {"field_id": "model", "experiment": 2, "status": "reported", "value": "Model Beta",
             "evidence": [{"passage_id": "P1", "quote": "Model Beta reaches 85.0% accuracy"}]},
            {"field_id": "accuracy", "experiment": 2, "status": "reported", "value": "85.0%",
             "evidence": [{"passage_id": "P1", "quote": "Model Beta reaches 85.0% accuracy"}]},
            {"field_id": "optimizer", "status": "not_reported", "reason": "Not stated."},
        ]}
    return {"fields": [
        {"field_id": "model", "status": "reported", "value": "Model Gamma",
         "evidence": [{"passage_id": "P1", "quote": "Model Gamma reaches 77.5% accuracy"}]},
        {"field_id": "accuracy", "status": "reported", "value": "77.5%",
         "evidence": [{"passage_id": "P1", "quote": "Model Gamma reaches 77.5% accuracy"}]},
        {"field_id": "optimizer", "status": "reported", "value": "Adam",
         "evidence": [{"passage_id": "P1", "quote": "We train with Adam."}]},
    ]}


class FakeModel:
    model_name = "fake-qwen"

    def __init__(self, plan=None):
        # paper key -> one entry per call: an exception to raise, or None to answer
        self.plan = plan or {}
        self.calls = []

    def chat_json(self, system, user, schema):
        key = next(k for k, text in TEXTS.items() if text.split(".")[0] in user)
        self.calls.append(key)
        if key == "broken":
            raise ExtractionError("The model reply has no list of fields.")
        pending = self.plan.get(key)
        if pending:
            error = pending.pop(0)
            if error is not None:
                raise error
        return reply_for(user)


@pytest.fixture
def session(db):
    @contextmanager
    def factory():
        yield db

    return factory


@pytest.fixture
def batch(client, db):
    papers = {}
    for key, text in TEXTS.items():
        paper_id = str(uuid4())
        save_extracted_paper(db, f"{key}.pdf", {"paper_id": paper_id, "page_count": 1, "pages": [
            {"page_number": 1, "source_id": f"{paper_id}:p1", "text": text}]})
        papers[key] = paper_id
    collection = client.post("/collections", json={"name": "Week 3 test"}).json()
    cid = collection["collection_id"]
    client.post(f"/collections/{cid}/papers", json={"paper_ids": list(papers.values())})
    created = client.post(f"/collections/{cid}/batches", json={
        "request_key": uuid4().hex, "paper_ids": list(papers.values()), "fields": FIELDS})
    assert created.status_code == 201, created.text
    body = created.json()
    jobs = {key: next(j["job_id"] for j in body["jobs"] if j["paper_id"] == pid)
            for key, pid in papers.items()}
    return {"collection_id": cid, "batch_id": body["batch_id"], "jobs": jobs, "papers": papers}


def progress(client, batch):
    return client.get(f"/collections/{batch['collection_id']}/batches/"
                      f"{batch['batch_id']}/progress").json()


def run(batch, key, model, session):
    return worker.run_extraction_job(batch["jobs"][key], model, session, sleep=lambda s: None)


def test_one_failure_does_not_stop_the_rest(client, batch, session):
    model = FakeModel()
    outcomes = {key: run(batch, key, model, session) for key in batch["jobs"]}

    assert outcomes["alpha"]["status"] == "finished"
    assert outcomes["gamma"]["status"] == "finished"
    assert outcomes["broken"]["status"] == "failed"
    assert "no list of fields" in outcomes["broken"]["error"]

    report = progress(client, batch)
    assert report["counts"] == {"queued": 0, "started": 0, "finished": 2, "failed": 1}
    assert report["percent_done"] == 100 and report["complete"] is True
    broken = next(p for p in report["papers"] if p["paper_id"] == batch["papers"]["broken"])
    assert broken["error"] and broken["attempts"] == 1


def test_saved_result_links_experiments_with_evidence(client, batch, session):
    outcome = run(batch, "alpha", FakeModel(), session)
    saved = client.get(f"/extractions/{outcome['extraction_id']}").json()
    fields = {f["field_id"]: f for f in saved["fields"]}

    assert saved["model"] == "fake-qwen" and saved["prompt_version"] == PROMPT_VERSION
    assert fields["exp1.model"]["value"] == "Model Alpha"
    assert fields["exp1.accuracy"]["value"] == "91.2%"
    assert fields["exp2.model"]["value"] == "Model Beta"
    assert fields["exp2.accuracy"]["value"] == "85.0%"
    assert fields["optimizer"]["status"] == "not_reported"
    quote = fields["exp2.accuracy"]["evidence"][0]
    assert quote["page"] == 1 and quote["quote"] == "Model Beta reaches 85.0% accuracy"


def test_reviewer_can_correct_a_result(client, batch, session):
    """Friday acceptance: correct a result; the original AI value is kept in history."""
    outcome = run(batch, "gamma", FakeModel(), session)
    saved = client.get(f"/extractions/{outcome['extraction_id']}").json()
    field = next(f for f in saved["fields"] if f["field_id"] == "accuracy")
    url = f"/extractions/{outcome['extraction_id']}/fields/{field['field_record_id']}"

    response = client.put(url, json={
        "field_id": "accuracy", "status": "reported", "value": "77.5% (test set)",
        "evidence": field["evidence"], "expected_version": field["version"],
        "review_state": "corrected", "change_reason": "Clarified the split",
        "actor": "Rama"})
    assert response.status_code == 200, response.text
    assert response.json()["review_state"] == "corrected"
    history = client.get(url + "/history").json()
    assert history and history[0]["before"]["value"] == "77.5%"


def test_transient_error_is_retried_automatically(client, batch, session):
    model = FakeModel({"gamma": [LLMUnavailableError("Ollama is not running")]})
    outcome = run(batch, "gamma", model, session)

    assert outcome["status"] == "finished"
    assert outcome["attempts"] == 2
    assert model.calls.count("gamma") == 2


def test_transient_error_gives_up_after_max_attempts(client, batch, session, monkeypatch):
    monkeypatch.setenv("EXTRACTION_MAX_ATTEMPTS", "2")
    errors = [LLMUnavailableError("down"), LLMUnavailableError("still down")]
    outcome = run(batch, "gamma", FakeModel({"gamma": errors}), session)

    assert outcome["status"] == "failed"
    assert "still down" in outcome["error"]
    assert progress(client, batch)["counts"]["failed"] == 1


def test_resume_reuses_the_extraction_saved_in_the_checkpoint(
        client, batch, session, db, monkeypatch):
    from app.services import workflow_store as store

    monkeypatch.setattr(dispatch, "enqueue_extraction", lambda job_id, revision: "rq-test")
    real_complete = store.complete_extraction

    def unavailable(*args):
        raise HTTPException(503, "database briefly unavailable")

    model = FakeModel()
    monkeypatch.setattr(store, "complete_extraction", unavailable)
    assert run(batch, "gamma", model, session)["status"] == "failed"
    state = db.get(WorkflowJob, UUID(batch["jobs"]["gamma"]))
    assert state.cursor["stage"] == "extracted" and state.cursor["extraction"]

    monkeypatch.setattr(store, "complete_extraction", real_complete)
    retried = client.post(f"/collections/{batch['collection_id']}/batches/"
                          f"{batch['batch_id']}/retry-failed")
    assert retried.status_code == 200, retried.text
    assert retried.json()["retried"] == [batch["jobs"]["gamma"]]
    assert db.get(Job, UUID(batch["jobs"]["gamma"])).status == "queued"

    assert run(batch, "gamma", model, session)["status"] == "finished"
    assert model.calls == ["gamma"]  # the model was not asked again


def test_second_worker_on_the_same_job_is_skipped(batch, session):
    from app.services import workflow_store as store
    from app.workflow_schemas import ClaimWrite

    with session() as db:
        store.claim(db, UUID(batch["jobs"]["gamma"]), ClaimWrite())
        db.commit()
    outcome = run(batch, "gamma", FakeModel(), session)
    assert outcome["status"] == "skipped"


def test_heartbeat_renews_the_lease_during_a_slow_model_call(batch, session, db, monkeypatch):
    """A model call longer than the lease must not lose the job."""
    import time as clock

    monkeypatch.setenv("EXTRACTION_HEARTBEAT_SECONDS", "0.05")

    class SlowModel(FakeModel):
        def chat_json(self, system, user, schema):
            clock.sleep(0.4)
            return super().chat_json(system, user, schema)

    outcome = run(batch, "gamma", SlowModel(), session)
    assert outcome["status"] == "finished"
    state = db.get(WorkflowJob, UUID(batch["jobs"]["gamma"]))
    # claim + heartbeats + final checkpoint + completion; heartbeats add revisions
    assert state.revision > 4


def test_small_questions_are_saved_and_not_repeated_after_a_crash(client, batch, session, monkeypatch):
    """The method of cells.py: real storage, evidence and checkpoint."""
    from app.extraction import cells
    from test_extraction_cells import Model

    kinds = {"model": ("name", True), "accuracy": ("number", True), "optimizer": ("name", False)}
    cells._SORTED.clear()
    model = Model(rows=[[("Model Alpha", "91.2%"), ("91.2%", "91.2%")],
                        [("Model Beta", "85.0%"), ("85.0%", "85.0%")]], kinds=kinds)
    model.small_questions = True

    real = worker.ExtractionWrite.model_validate
    monkeypatch.setattr(worker.ExtractionWrite, "model_validate", staticmethod(
        lambda value: (_ for _ in ()).throw(LLMUnavailableError("crash after the checkpoint"))))
    worker.run_once(batch["jobs"]["alpha"], model, session, allow_retry=True)
    asked = len(model.calls)
    monkeypatch.setattr(worker.ExtractionWrite, "model_validate", real)

    assert run(batch, "alpha", model, session)["status"] == "finished"
    assert len(model.calls) == asked > 0
    saved = client.get(f"/collections/{batch['collection_id']}/extractions").json()[0]
    values = {f["field_id"]: f["value"] or f["status"] for f in saved["fields"]}
    assert values == {"exp1.model": "Model Alpha", "exp1.accuracy": "91.2%", "exp2.model": "Model Beta",
                      "exp2.accuracy": "85.0%", "optimizer": "not_reported"}
    assert saved["prompt_version"] == "extraction-v7"
    cells._SORTED.clear()


def test_the_worker_uses_the_table_model_by_default(monkeypatch):
    monkeypatch.setenv("EXTRACTION_MODEL", "some-model:1b")
    model = worker.ExtractionModel()
    assert model.model_name == "some-model:1b" and worker._method(model)[1] == "extraction-v7"
    monkeypatch.delenv("EXTRACTION_MODEL")
    assert worker.ExtractionModel().model_name == "qwen3.5:4b"
