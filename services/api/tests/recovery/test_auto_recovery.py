"""Automatic recovery of interrupted jobs (Week 6, #28): committed records, real Redis."""

import subprocess
import sys
from datetime import timedelta
from uuid import UUID

import pytest
from app import recovery
from app.database import SessionLocal
from app.extraction import dispatch, worker
from app.llm.ollama import LLMUnavailableError
from app.services import workflow_store as store
from app.workflow_models import WorkflowJob
from batch_restart_worker import LoggedModel
from redis.exceptions import ConnectionError as RedisDown
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from test_batch_restart import HERE, make_batch, rq_queue  # noqa: F401 - fixtures


def go(batch):
    with SessionLocal() as db:
        return recovery.recover(db, UUID(batch.bid))


def make_idle(batch, **values):
    """Stand-in for waiting: nothing happened to this batch's jobs for an hour."""
    with SessionLocal.begin() as db:
        db.execute(update(WorkflowJob).where(WorkflowJob.batch_id == UUID(batch.bid)).values(
            updated_at=store.now(db) - timedelta(hours=1), **values))


def test_batch_resumes_after_a_crash_without_pressing_run(make_batch, rq_queue):  # noqa: F811
    batch = make_batch(3)
    batch.work("Model N1")
    batch.crash("Model N2", "model")
    rq_queue.delete(delete_jobs=True)  # the computer restarted: Redis is empty too

    assert go(batch) == {"requeued": [], "failed": []}  # too early: the worker may be alive
    batch.expire_lease("Model N2")
    make_idle(batch)
    assert set(go(batch)["requeued"]) == {batch.jobs["Model N2"], batch.jobs["Model N3"]}
    assert go(batch) == {"requeued": [], "failed": []}  # now they only wait for their turn
    assert rq_queue.count == 2
    rq_queue.work()

    assert batch.progress()["complete"] is True
    assert go(batch) == {"requeued": [], "failed": []}
    assert batch.calls().count("Model N1") == 1
    batch.assert_saved_once()


def test_batch_that_was_never_started_is_left_alone(make_batch, rq_queue):  # noqa: F811
    batch = make_batch(2)
    make_idle(batch)
    assert go(batch) == {"requeued": [], "failed": []}
    assert rq_queue.count == 0


def test_submitted_batch_lost_before_the_first_claim(make_batch, rq_queue):  # noqa: F811
    """"Run" was pressed, but Redis lost its queue before any worker took a paper."""
    batch, other = make_batch(2), make_batch(1)
    batch.post("run")
    rq_queue.delete(delete_jobs=True)
    assert go(batch) == {"requeued": [], "failed": []}  # too early: it was only just created

    make_idle(batch)
    make_idle(other)
    assert set(go(batch)["requeued"]) == set(batch.jobs.values())
    assert go(other) == {"requeued": [], "failed": []}  # nobody pressed run for this one
    assert go(batch) == {"requeued": [], "failed": []}
    rq_queue.work()
    assert batch.progress()["complete"] is True
    batch.assert_saved_once()


def test_run_pressed_while_redis_is_down_starts_later(make_batch, rq_queue, monkeypatch):  # noqa: F811
    batch = make_batch(1)

    def down(job_id, revision):
        raise RedisDown("closed")

    with monkeypatch.context() as patch:
        patch.setattr(dispatch, "enqueue_extraction", down)
        response = batch.client.post(f"/collections/{batch.cid}/batches/{batch.bid}/run")
    assert response.status_code == 503
    make_idle(batch)
    assert go(batch)["requeued"] == list(batch.jobs.values())
    rq_queue.work()
    batch.assert_saved_once()


def test_paper_waiting_for_its_automatic_retry_is_left_alone(make_batch, rq_queue):  # noqa: F811
    batch = make_batch(1)
    errors, seen = [LLMUnavailableError("Ollama is not running")], []

    def fail_once(name):
        if errors:
            raise errors.pop()

    outcome = worker.run_extraction_job(
        batch.jobs["Model N1"], LoggedModel(batch.log, before_reply=fail_once),
        sleep=lambda seconds: seen.append(go(batch)))
    assert seen == [{"requeued": [], "failed": []}]
    assert outcome["status"] == "finished"


def test_paper_that_keeps_killing_its_worker_is_given_up(make_batch, rq_queue):  # noqa: F811
    batch = make_batch(2)
    batch.crash("Model N1", "model")
    batch.expire_lease("Model N1")
    with SessionLocal.begin() as db:
        db.get(WorkflowJob, UUID(batch.jobs["Model N1"])).attempts = recovery.max_attempts()

    assert go(batch)["failed"] == [batch.jobs["Model N1"]]
    paper = batch.paper("Model N1")
    assert paper["status"] == "failed" and "stopped 6 times" in paper["error"]

    # The user can still retry it, and the other paper is not affected.
    batch.post("retry-failed")
    batch.post("run")
    rq_queue.work()
    assert batch.progress()["counts"]["finished"] == 2
    batch.assert_saved_once()


@pytest.mark.parametrize("error", [
    RedisDown("redis://:secret@host"),
    OperationalError("SELECT secret", {}, Exception("closed"))])
def test_outage_skips_the_round_and_keeps_the_details_private(monkeypatch, caplog, error):
    def down(*args):
        raise error

    monkeypatch.setattr(recovery, "recover", down)
    with caplog.at_level("INFO"):
        assert recovery.run_round(SessionLocal) is False
    assert type(error).__name__ in caplog.text and "secret" not in caplog.text


def test_command_runs_one_round(make_batch, rq_queue):  # noqa: F811
    batch = make_batch(1)
    batch.crash("Model N1", "complete")
    batch.expire_lease("Model N1")
    done = subprocess.run([sys.executable, "-m", "app.recovery", "--once", "--batch", batch.bid],
                          cwd=HERE.parents[1], capture_output=True, text=True, timeout=60,
                          check=False)
    assert done.returncode == 0, done.stderr
    assert "1 put back on the queue" in done.stderr
    assert rq_queue.count == 1
    rq_queue.work()
    assert batch.calls() == ["Model N1"]  # the saved answer was used, no second model call
    batch.assert_saved_once()


def test_lease_is_short_but_never_too_short(monkeypatch):
    monkeypatch.delenv("EXTRACTION_LEASE_SECONDS", raising=False)
    assert worker.lease_seconds() == 300
    assert worker.heartbeat_seconds(300) == 100
    monkeypatch.setenv("EXTRACTION_LEASE_SECONDS", "1")
    assert worker.lease_seconds() == 30  # storage accepts no less


def test_live_worker_outlasts_a_short_lease(make_batch, monkeypatch):  # noqa: F811
    """The heartbeat keeps a slow paper reserved, so recovery does not take it."""
    import time

    batch, seen = make_batch(1), []
    real = worker._Heartbeat
    monkeypatch.setattr(worker, "_Heartbeat", lambda renew, interval: real(renew, 0.2))

    def slow(name):
        batch.expire_soon(name)
        time.sleep(2.5)
        seen.append(go(batch))

    batch.expire_soon = lambda name: _expire_in(batch.jobs[name], 1)
    assert batch.work("Model N1", LoggedModel(batch.log, before_reply=slow))["status"] == "finished"
    assert seen == [{"requeued": [], "failed": []}]


def _expire_in(job_id, seconds):
    with SessionLocal.begin() as db:
        workflow = db.get(WorkflowJob, UUID(job_id))
        workflow.lease_expires_at = store.now(db) + timedelta(seconds=seconds)
