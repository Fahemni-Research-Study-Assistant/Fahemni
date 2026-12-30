"""Batch interruption, restart and duplicate prevention (Week 5, Rama, #23).

Unlike the other extraction tests, nothing here shares one rolled-back
transaction: records are really committed, jobs go through real Redis and RQ, and
"crashed" workers are separate processes that are killed. Only the model is fake.
"""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from app.database import SessionLocal
from app.extraction import dispatch, worker
from app.llm.ollama import LLMUnavailableError
from app.main import app
from app.models import Job, Paper, Passage
from app.services import workflow_store as store
from app.services.paper_store import save_extracted_paper
from app.workflow_models import (
    BatchRun,
    Collection,
    CollectionPaper,
    ExtractionEvidence,
    ExtractionField,
    ExtractionRecord,
    WorkflowJob,
)
from batch_restart_worker import LoggedModel
from fastapi.testclient import TestClient
from rq import SimpleWorker
from rq.exceptions import NoSuchJobError
from rq.job import Job as RQJob
from rq.job import JobStatus
from sqlalchemy import delete, func, select
from sqlalchemy.exc import OperationalError

HERE = Path(__file__).parent
FIELDS = [{"field_id": "model", "description": "Model evaluated"},
          {"field_id": "accuracy", "description": "Reported accuracy"}]


class Batch:
    """A committed collection of papers and one batch, driven through the API."""

    def __init__(self, client, log, papers):
        self.client, self.log = client, log
        self.papers = {}
        with SessionLocal() as db:
            for number in range(1, papers + 1):
                paper_id = str(uuid4())
                save_extracted_paper(db, f"n{number}.pdf", {
                    "paper_id": paper_id, "page_count": 1, "pages": [{
                        "page_number": 1, "source_id": f"{paper_id}:p1",
                        "text": f"Model N{number} reaches 8{number}.5% accuracy on Dataset X."}]})
                self.papers[f"Model N{number}"] = paper_id
        self.cid = client.post("/collections", json={"name": "Restart"}).json()["collection_id"]
        client.post(f"/collections/{self.cid}/papers",
                    json={"paper_ids": list(self.papers.values())})
        self.request = {"request_key": uuid4().hex, "fields": FIELDS,
                        "paper_ids": list(self.papers.values())}
        self.bid, self.jobs = self.create(self.request)

    def create(self, request):
        response = self.client.post(f"/collections/{self.cid}/batches", json=request)
        assert response.status_code == 201, response.text
        names = {paper_id: name for name, paper_id in self.papers.items()}
        body = response.json()
        return body["batch_id"], {names[j["paper_id"]]: j["job_id"] for j in body["jobs"]}

    def post(self, action, bid=None):
        response = self.client.post(f"/collections/{self.cid}/batches/{bid or self.bid}/{action}")
        assert response.status_code == 200, response.text
        return response.json()

    def progress(self, bid=None):
        return self.client.get(
            f"/collections/{self.cid}/batches/{bid or self.bid}/progress").json()

    def paper(self, name, bid=None):
        return next(p for p in self.progress(bid)["papers"] if p["paper_id"] == self.papers[name])

    def calls(self):
        return self.log.read_text(encoding="utf-8").split("\n")[:-1] if self.log.exists() else []

    def work(self, name, model=None):
        return worker.run_extraction_job(self.jobs[name], model or LoggedModel(self.log),
                                         sleep=lambda seconds: None)

    def crash(self, name, moment):
        """Start a worker process on one paper and kill it at the given moment."""
        env = dict(os.environ, PYTHONPATH=str(HERE.parents[1]))
        process = subprocess.Popen(
            [sys.executable, str(HERE / "batch_restart_worker.py"), self.jobs[name], moment,
             str(self.log)],
            env=env, stdout=subprocess.PIPE, text=True)
        try:
            assert process.stdout.readline().strip() == "HANGING"
        finally:
            process.kill()
            process.wait(timeout=30)
            process.stdout.close()

    def expire_lease(self, name):
        """Stand-in for waiting until the dead worker's lease runs out."""
        with SessionLocal.begin() as db:
            workflow = db.get(WorkflowJob, UUID(self.jobs[name]))
            workflow.lease_expires_at = store.now(db) - timedelta(seconds=1)

    def assert_saved_once(self):
        """Every paper has exactly one result, with its own values and one quote each."""
        saved = self.client.get(f"/collections/{self.cid}/extractions").json()
        assert sorted(r["paper_id"] for r in saved) == sorted(self.papers.values())
        for record in saved:
            name = next(n for n, pid in self.papers.items() if pid == record["paper_id"])
            fields = {f["field_id"]: f for f in record["fields"]}
            assert len(record["fields"]) == 2
            assert fields["exp1.model"]["value"] == name
            assert fields["exp1.accuracy"]["value"] == f"8{name[-1]}.5%"
            assert all(len(f["evidence"]) == 1 for f in record["fields"])

    def delete(self):
        papers = [UUID(p) for p in self.papers.values()]
        cid = UUID(self.cid)
        with SessionLocal.begin() as db:
            jobs = list(db.scalars(select(Job.job_id).where(Job.paper_id.in_(papers))))
            for model, condition in (
                (ExtractionEvidence, ExtractionEvidence.paper_id.in_(papers)),
                (ExtractionField, ExtractionField.paper_id.in_(papers)),
                (ExtractionRecord, ExtractionRecord.paper_id.in_(papers)),
                (WorkflowJob, WorkflowJob.job_id.in_(jobs)),
                (Job, Job.job_id.in_(jobs)),
                (BatchRun, BatchRun.collection_id == cid),
                (CollectionPaper, CollectionPaper.collection_id == cid),
                (Collection, Collection.collection_id == cid),
                (Passage, Passage.paper_id.in_(papers)),
                (Paper, Paper.paper_id.in_(papers)),
            ):
                db.execute(delete(model).where(condition))


@pytest.fixture
def make_batch(tmp_path):
    made = []
    with TestClient(app) as client:
        def make(papers):
            made.append(Batch(client, tmp_path / "calls.log", papers))
            return made[-1]

        try:
            yield make
        finally:
            for batch in made:
                batch.delete()


@pytest.fixture
def rq_queue(monkeypatch, tmp_path):
    """A private queue on the real Redis; work() empties it like the Compose worker."""
    monkeypatch.setenv("EXTRACTION_QUEUE", f"week5-test-{uuid4()}")
    monkeypatch.setattr(worker, "ExtractionModel", lambda: LoggedModel(tmp_path / "calls.log"))
    queue = dispatch.extraction_queue()
    queue.work = lambda: SimpleWorker([queue], connection=queue.connection).work(burst=True)
    seen = set()
    real_enqueue = dispatch.enqueue_extraction
    monkeypatch.setattr(dispatch, "enqueue_extraction",
                        lambda *args: seen.add(rq_id := real_enqueue(*args)) or rq_id)
    try:
        yield queue
    finally:
        for rq_id in seen:
            try:
                RQJob.fetch(rq_id, connection=queue.connection).delete()
            except NoSuchJobError:
                pass  # already deleted with the queue
        queue.delete(delete_jobs=True)


def test_batch_finishes_after_the_worker_is_killed(make_batch, rq_queue):
    """Two papers done, the worker dies on the third, two never started."""
    batch = make_batch(5)
    batch.work("Model N1")
    batch.work("Model N2")
    batch.crash("Model N3", "model")

    report = batch.progress()
    assert report["counts"] == {"queued": 2, "started": 1, "finished": 2, "failed": 0}
    assert report["complete"] is False

    # The dead worker's lease still protects its paper; only the untouched ones run.
    first = batch.post("run")
    assert set(first["enqueued"]) == {batch.jobs["Model N4"], batch.jobs["Model N5"]}

    batch.expire_lease("Model N3")
    assert batch.jobs["Model N3"] in batch.post("run")["enqueued"]
    rq_queue.work()

    report = batch.progress()
    assert report["counts"] == {"queued": 0, "started": 0, "finished": 5, "failed": 0}
    assert report["complete"] is True
    assert batch.paper("Model N3")["attempts"] == 2
    batch.assert_saved_once()
    # Finished papers were not read again; only the interrupted one was.
    assert {name: batch.calls().count(name) for name in batch.papers} == {
        "Model N1": 1, "Model N2": 1, "Model N3": 2, "Model N4": 1, "Model N5": 1}


def test_killed_after_the_model_answered_does_not_ask_again(make_batch, rq_queue):
    batch = make_batch(1)
    batch.crash("Model N1", "complete")
    assert batch.paper("Model N1")["stage"] == "extracted"
    assert batch.paper("Model N1")["status"] == "started"

    batch.expire_lease("Model N1")
    batch.post("run")
    rq_queue.work()

    assert batch.paper("Model N1")["status"] == "finished"
    assert batch.calls() == ["Model N1"]
    batch.assert_saved_once()


def test_batch_survives_losing_the_redis_queue(make_batch, rq_queue):
    batch = make_batch(3)
    batch.post("run")
    assert rq_queue.count == 3
    rq_queue.delete(delete_jobs=True)  # Redis restarted without its data
    assert rq_queue.count == 0

    assert len(batch.post("run")["enqueued"]) == 3
    rq_queue.work()
    assert batch.progress()["complete"] is True
    batch.assert_saved_once()


@pytest.mark.parametrize("rq_status", [JobStatus.QUEUED, JobStatus.STARTED])
def test_worker_killed_just_before_it_claims_the_paper(make_batch, rq_queue, rq_status):
    """The job has left the RQ queue but the database never saw a claim: queue it again.

    RQ still calls it "queued" for a moment after a worker took it, then "started".
    """
    batch = make_batch(1)
    rq_id = batch.post("run")["rq_job_ids"][0]
    rq_queue.remove(rq_id)
    RQJob.fetch(rq_id, connection=rq_queue.connection).set_status(rq_status)

    again = batch.post("run")["rq_job_ids"]
    assert again != [rq_id]
    assert batch.post("run")["rq_job_ids"] == again  # still only one waiting copy
    assert rq_queue.count == 1
    rq_queue.work()
    assert batch.progress()["complete"] is True
    batch.assert_saved_once()


def test_pressing_run_many_times_does_the_work_once(make_batch, rq_queue):
    batch = make_batch(3)
    replies = [batch.post("run") for _ in range(4)]
    assert all(reply["rq_job_ids"] == replies[0]["rq_job_ids"] for reply in replies)
    assert rq_queue.count == 3
    rq_queue.work()

    assert batch.post("run")["enqueued"] == []
    assert batch.post("retry-failed")["retried"] == []
    rq_queue.work()
    assert sorted(batch.calls()) == ["Model N1", "Model N2", "Model N3"]
    batch.assert_saved_once()


def test_creating_the_same_batch_twice_adds_no_jobs(make_batch):
    batch = make_batch(2)
    assert batch.create(batch.request) == (batch.bid, batch.jobs)
    with SessionLocal() as db:
        papers = [UUID(p) for p in batch.papers.values()]
        assert db.scalar(select(func.count()).select_from(Job)
                         .where(Job.paper_id.in_(papers))) == 2


def test_two_workers_on_one_paper_save_one_result(make_batch):
    batch = make_batch(1)
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(lambda _: batch.work("Model N1")["status"], range(4)))
    assert sorted(outcomes) == ["finished", "skipped", "skipped", "skipped"]
    assert batch.calls() == ["Model N1"]
    batch.assert_saved_once()


def test_a_slow_worker_cannot_overwrite_its_replacement(make_batch):
    """The first worker freezes past its lease; a second one finishes the paper."""
    batch = make_batch(1)
    second = []

    def freeze(name):
        batch.expire_lease(name)
        second.append(batch.work(name))

    first = batch.work("Model N1", LoggedModel(batch.log, before_reply=freeze))
    assert second[0]["status"] == "finished"
    assert first["status"] == "lost"
    assert batch.paper("Model N1")["status"] == "finished"
    assert batch.paper("Model N1")["extraction_id"] == second[0]["extraction_id"]
    batch.assert_saved_once()


def test_paper_with_a_different_saved_result_fails_clearly(make_batch):
    """A second batch must not replace the saved result, nor stay "started" forever."""
    batch = make_batch(1)
    batch.work("Model N1")
    saved = batch.client.get(f"/collections/{batch.cid}/extractions").json()

    fields = [*FIELDS, {"field_id": "optimizer", "description": "Training optimizer"}]
    bid, jobs = batch.create({**batch.request, "request_key": uuid4().hex, "fields": fields})
    outcome = worker.run_extraction_job(jobs["Model N1"], LoggedModel(batch.log))

    assert outcome["status"] == "failed"
    paper = batch.paper("Model N1", bid)
    assert paper["status"] == "failed" and "already exists" in paper["error"]
    assert batch.progress(bid)["complete"] is True
    assert batch.client.get(f"/collections/{batch.cid}/extractions").json() == saved


def test_unexpected_error_fails_the_paper_at_once(make_batch):
    batch = make_batch(1)

    def bug(name):
        raise KeyError("a bug")

    outcome = batch.work("Model N1", LoggedModel(batch.log, before_reply=bug))
    assert outcome["status"] == "failed"
    assert "KeyError" in batch.paper("Model N1")["error"]
    assert batch.work("Model N1")["status"] == "skipped"  # waits for an explicit retry


def test_batch_is_not_complete_while_a_retry_is_waiting(make_batch, rq_queue):
    """The waiting paper is queued, not failed: progress stays open, and another
    worker can take over if this one dies during the wait."""
    batch = make_batch(1)
    errors, seen = [LLMUnavailableError("Ollama is not running")], []

    def fail_once(name):
        if errors:
            raise errors.pop()

    def wait(seconds):
        seen.append(batch.progress())
        assert batch.post("run")["enqueued"] == [batch.jobs["Model N1"]]
        rq_queue.work()

    outcome = worker.run_extraction_job(
        batch.jobs["Model N1"], LoggedModel(batch.log, before_reply=fail_once), sleep=wait)
    assert seen[0]["complete"] is False
    assert seen[0]["counts"] == {"queued": 1, "started": 0, "finished": 0, "failed": 0}
    assert outcome["status"] == "skipped"  # the other worker finished it during the wait
    assert batch.progress()["complete"] is True
    batch.assert_saved_once()


def test_short_database_outage_is_retried(make_batch, monkeypatch):
    batch = make_batch(1)
    real, down = store.complete_extraction, [True]

    def flaky(*args):
        if down and down.pop():
            raise OperationalError("SELECT secret", {"p": "private text"}, Exception("closed"))
        return real(*args)

    monkeypatch.setattr(store, "complete_extraction", flaky)
    outcome = batch.work("Model N1")
    assert outcome["status"] == "finished" and outcome["attempts"] == 2
    assert batch.calls() == ["Model N1"]  # the answer came from the checkpoint
    batch.assert_saved_once()


def test_lasting_database_error_never_shows_sql_or_paper_text(make_batch, monkeypatch):
    batch = make_batch(1)

    def down(*args):
        raise OperationalError("SELECT secret", {"p": "private text"}, Exception("closed"))

    monkeypatch.setattr(store, "complete_extraction", down)
    assert batch.work("Model N1")["status"] == "failed"
    error = batch.paper("Model N1")["error"]
    assert "database" in error and "secret" not in error and "private" not in error
