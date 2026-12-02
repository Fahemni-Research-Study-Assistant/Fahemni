"""Run / retry / progress endpoints (queue faked, no Redis)."""

from uuid import UUID, uuid4

import pytest
from app.extraction import dispatch
from app.extraction.builder import MAX_FIELDS
from app.workflow_models import BatchRun
from redis.exceptions import ConnectionError as RedisConnectionError
from test_extraction_worker import FakeModel, batch, run, session  # noqa: F401


@pytest.fixture
def queue(monkeypatch):
    sent = []
    monkeypatch.setattr(dispatch, "enqueue_extraction",
                        lambda job_id, revision: sent.append(str(job_id)) or f"rq-{job_id}")
    return sent


def url(b, action):
    return f"/collections/{b['collection_id']}/batches/{b['batch_id']}/{action}"


def test_run_enqueues_every_waiting_paper(client, batch, queue):  # noqa: F811
    response = client.post(url(batch, "run"))
    assert response.status_code == 200
    assert sorted(response.json()["enqueued"]) == sorted(batch["jobs"].values())
    assert sorted(queue) == sorted(batch["jobs"].values())


def test_run_skips_papers_already_done_or_running(client, batch, queue, session):  # noqa: F811
    run(batch, "gamma", FakeModel(), session)  # finished
    response = client.post(url(batch, "run"))
    assert batch["jobs"]["gamma"] not in response.json()["enqueued"]
    assert len(response.json()["enqueued"]) == 2


def test_retry_failed_only_touches_failed_papers(client, batch, queue, session):  # noqa: F811
    for key in batch["jobs"]:
        run(batch, key, FakeModel(), session)
    response = client.post(url(batch, "retry-failed"))
    assert response.json()["retried"] == [batch["jobs"]["broken"]]
    assert queue == [batch["jobs"]["broken"]]
    counts = client.get(url(batch, "progress")).json()["counts"]
    assert counts == {"queued": 1, "started": 0, "finished": 2, "failed": 0}


def test_queue_down_returns_503(client, batch, monkeypatch):  # noqa: F811
    def down(job_id, revision):
        raise RedisConnectionError("down")

    monkeypatch.setattr(dispatch, "enqueue_extraction", down)
    assert client.post(url(batch, "run")).status_code == 503


def test_progress_before_running(client, batch):  # noqa: F811
    report = client.get(url(batch, "progress")).json()
    assert report["total"] == 3
    assert report["counts"]["queued"] == 3
    assert report["percent_done"] == 0 and report["complete"] is False
    assert [f["field_id"] for f in report["fields"]] == ["model", "accuracy", "optimizer"]


def test_unknown_batch_or_wrong_collection(client, batch):  # noqa: F811
    assert client.get(f"/collections/{batch['collection_id']}/batches/{uuid4()}/progress"
                      ).status_code == 404
    other = client.post("/collections", json={"name": "Other"}).json()["collection_id"]
    assert client.post(f"/collections/{other}/batches/{batch['batch_id']}/run"
                       ).status_code == 404


def batch_with(client, base, count):
    fields = [{"field_id": f"field{i}", "description": "Something"} for i in range(count)]
    created = client.post(f"/collections/{base['collection_id']}/batches", json={
        "request_key": uuid4().hex, "paper_ids": [base["papers"]["gamma"]], "fields": fields})
    assert created.status_code == 201, created.text
    body = created.json()
    return {**base, "batch_id": body["batch_id"], "jobs": {"gamma": body["jobs"][0]["job_id"]}}


def test_batch_at_the_field_limit_can_run(client, batch, queue):  # noqa: F811
    ok = batch_with(client, batch, MAX_FIELDS)
    assert client.post(url(ok, "run")).status_code == 200
    assert queue == [ok["jobs"]["gamma"]]


def test_legacy_batch_over_the_field_limit_is_rejected(client, batch, queue, session, db):  # noqa: F811
    """Batches stored before creation was limited to eight remain protected."""
    big = batch_with(client, batch, MAX_FIELDS)
    # Simulate a historical row; the creation endpoint now rejects nine fields.
    stored = db.get(BatchRun, UUID(big["batch_id"]))
    stored.fields = [
        {"field_id": f"field{i}", "description": "Something"} for i in range(MAX_FIELDS + 1)
    ]
    db.commit()
    for action in ("run", "retry-failed"):
        response = client.post(url(big, action))
        assert response.status_code == 422
        assert f"at most {MAX_FIELDS}" in response.json()["detail"]
    assert queue == []

    # A job that reaches a worker anyway fails clearly, without a model call.
    model = FakeModel()
    outcome = run(big, "gamma", model, session)
    assert outcome["status"] == "failed" and f"at most {MAX_FIELDS}" in outcome["error"]
    assert model.calls == []
