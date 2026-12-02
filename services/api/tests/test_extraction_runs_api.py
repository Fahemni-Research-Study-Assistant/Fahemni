"""Run / retry / progress endpoints (queue faked, no Redis)."""

from uuid import uuid4

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from test_extraction_worker import FakeModel, batch, run, session  # noqa: F401

from app.extraction import dispatch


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
