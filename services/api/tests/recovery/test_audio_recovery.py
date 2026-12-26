"""Recovery of abandoned audio jobs through real Redis (Week 4, Rama, #18).

Unlike test_audio_jobs.py, records are really committed, jobs go through real Redis
and RQ, and "crashed" workers are separate RQ worker processes that are killed. Only
the speech engine is fake, and leases are expired by hand instead of waiting.
"""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from app.audio import dispatch, worker
from app.audio_models import AudioRecord, AudioSource
from app.database import SessionLocal
from app.main import app
from app.models import Job, Paper, Passage
from app.services import workflow_store as store
from app.services.paper_store import save_extracted_paper
from app.workflow_models import WorkflowJob
from audio_recovery_worker import LoggedSynthesizer, PortableWorker
from fastapi.testclient import TestClient
from rq.job import Job as RQJob
from rq.job import JobStatus
from sqlalchemy import delete

HERE = Path(__file__).parent
TEXT = "Gradient descent lowers the loss step by step."


class Audio:
    """One committed audio request, driven through the API and a private queue."""

    def __init__(self, client, log, queue):
        self.client, self.log, self.queue = client, log, queue
        self.paper_id = str(uuid4())
        source_id = f"{self.paper_id}:p1"
        with SessionLocal() as db:
            save_extracted_paper(db, "audio.pdf", {
                "paper_id": self.paper_id, "page_count": 1,
                "pages": [{"page_number": 1, "source_id": source_id, "text": TEXT}]})
        response = client.post(f"/papers/{self.paper_id}/audio-records", json={
            "request_key": uuid4().hex, "kind": "read_aloud", "source_kind": "selection",
            "text": TEXT, "generation": {"voice": "test"},
            "sources": [{"page_number": 1, "source_id": source_id,
                         "start_offset": 0, "end_offset": len(TEXT)}]})
        assert response.status_code == 201, response.text
        self.id, self.job_id = response.json()["audio_id"], response.json()["job_id"]

    def post(self, path):
        response = self.client.post(path)
        assert response.status_code == 200, response.text
        return response.json()

    def run(self):
        return self.post(f"/audio-records/{self.id}/run")

    def recover(self):
        """Recover all audio jobs; True if this one was among them."""
        return self.job_id in self.post("/audio-jobs/recover")["enqueued"]

    def progress(self):
        return self.client.get(f"/audio-records/{self.id}/progress").json()

    def rq_status(self, rq_id):
        return RQJob.fetch(rq_id, connection=self.queue.connection).get_status()

    def speech_calls(self):
        return len(self.log.read_text(encoding="utf-8").splitlines()) if self.log.exists() else 0

    def crash(self, moment):
        """Let a real RQ worker process take the job, and kill it at the given moment."""
        process = subprocess.Popen(
            [sys.executable, str(HERE / "audio_recovery_worker.py"), moment, str(self.log)],
            env=dict(os.environ, PYTHONPATH=str(HERE.parents[1])),
            stdout=subprocess.PIPE, text=True)
        try:
            assert process.stdout.readline().strip() == "HANGING"
        finally:
            process.kill()
            process.wait(timeout=30)
            process.stdout.close()

    def expire_lease(self):
        """Stand-in for waiting until the dead worker's lease runs out."""
        with SessionLocal.begin() as db:
            workflow = db.get(WorkflowJob, UUID(self.job_id))
            workflow.lease_expires_at = store.now(db) - timedelta(seconds=1)

    def work(self):
        """Empty the queue like a restarted worker."""
        PortableWorker([self.queue], connection=self.queue.connection).work(burst=True)

    def assert_finished(self, attempts, speech_calls):
        report = self.progress()
        assert (report["status"], report["percent"]) == ("finished", 100), report
        assert (report["attempts"], self.speech_calls()) == (attempts, speech_calls)
        saved = self.client.get(f"/audio-records/{self.id}").json()
        assert saved["transcript"] == TEXT
        assert self.client.get(report["content_url"]).content[:4] == b"RIFF"

    def delete(self):
        paper, audio, job = UUID(self.paper_id), UUID(self.id), UUID(self.job_id)
        with SessionLocal.begin() as db:
            for model, condition in ((AudioSource, AudioSource.audio_id == audio),
                                     (AudioRecord, AudioRecord.audio_id == audio),
                                     (WorkflowJob, WorkflowJob.job_id == job),
                                     (Job, Job.job_id == job),
                                     (Passage, Passage.paper_id == paper),
                                     (Paper, Paper.paper_id == paper)):
                db.execute(delete(model).where(condition))


@pytest.fixture
def audio(monkeypatch, tmp_path):
    log = tmp_path / "calls.log"
    monkeypatch.setenv("AUDIO_QUEUE", f"audio-test-{uuid4()}")
    monkeypatch.setenv("AUDIO_RETRY_DELAY", "0")
    monkeypatch.setattr(worker, "get_synthesizer", lambda: LoggedSynthesizer(log))
    queue = dispatch.audio_queue()
    with TestClient(app) as client:
        record = Audio(client, log, queue)
        try:
            yield record
        finally:
            record.delete()
            for key in queue.connection.scan_iter(f"rq:job:audio-{record.job_id}-*"):
                queue.connection.delete(key)
            queue.delete(delete_jobs=True)


def test_job_of_a_killed_worker_is_recovered_and_finished(audio):
    """The worker dies during speech: RQ still says "started", the lease runs out."""
    (rq_id,) = audio.run()["rq_job_ids"]
    audio.crash("speech")
    assert audio.rq_status(rq_id) == JobStatus.STARTED
    assert audio.progress()["status"] == "started"
    # The lease still protects the job: its worker may only be slow.
    assert not audio.recover() and audio.run()["enqueued"] is False

    audio.expire_lease()
    assert audio.recover()
    audio.work()
    audio.assert_finished(attempts=2, speech_calls=2)
    assert not audio.recover()


def test_expired_lease_is_recovered_while_redis_says_started(audio):
    """A second worker takes the recovered job and dies before claiming it.

    The database then has an expired lease, and the RQ job of the same revision stays
    "started" with nobody working on it.
    """
    audio.run()
    audio.crash("speech")
    audio.expire_lease()
    (rq_id,) = audio.run()["rq_job_ids"]
    audio.crash("claim")
    assert audio.rq_status(rq_id) == JobStatus.STARTED and len(audio.queue) == 0

    assert audio.recover()
    assert len(audio.queue) == 1  # really queued again, not only reported
    audio.work()
    audio.assert_finished(attempts=2, speech_calls=2)


def test_worker_killed_while_taking_the_job_from_redis(audio):
    """RQ moves a job to an "intermediate" list first and still calls it "queued"."""
    (rq_id,) = audio.run()["rq_job_ids"]
    audio.queue.connection.lmove(audio.queue.key, audio.queue.intermediate_queue_key)
    assert audio.rq_status(rq_id) == JobStatus.QUEUED and len(audio.queue) == 0

    assert audio.recover()
    audio.work()
    audio.assert_finished(attempts=1, speech_calls=1)


def test_repeated_recovery_generates_speech_once(audio):
    audio.run()
    audio.crash("claim")
    for _ in range(3):
        assert audio.recover()
        audio.run()
    assert len(audio.queue) == 1
    audio.work()
    audio.assert_finished(attempts=1, speech_calls=1)


def test_duplicate_jobs_run_only_once(audio):
    """Even if several workers get the same abandoned job, the lease lets one run it."""
    audio.run()
    audio.crash("speech")
    audio.expire_lease()
    with ThreadPoolExecutor(4) as pool:
        outcomes = list(pool.map(
            lambda _: worker.run_audio_job(audio.job_id)["status"], range(4)))
    assert sorted(outcomes) == ["finished", "skipped", "skipped", "skipped"]
    audio.assert_finished(attempts=2, speech_calls=2)


def test_slow_worker_cannot_replace_the_recovered_result(audio):
    """The first worker was only frozen and wakes up after another one finished."""
    def takeover():
        audio.expire_lease()
        assert audio.recover()
        audio.work()

    outcome = worker.run_audio_job(audio.job_id, LoggedSynthesizer(audio.log, takeover))
    assert outcome["status"] == "lost"
    audio.assert_finished(attempts=2, speech_calls=2)


def test_job_waiting_for_its_automatic_retry_is_not_failed(audio):
    """If the worker dies during the wait, recovery must still find the job."""
    seen = []
    outcome = worker.run_audio_job(
        audio.job_id, LoggedSynthesizer(audio.log, fail_first=1),
        sleep=lambda seconds: seen.append(audio.progress()["status"]))
    assert seen == ["queued"] and outcome["status"] == "finished"
    audio.assert_finished(attempts=2, speech_calls=2)


def test_automatic_recovery_resumes_audio_of_a_killed_worker(audio):
    """The Week 6 recovery process (#28) also covers audio, without any request."""
    from app import recovery

    def go():
        with SessionLocal() as db:
            return audio.job_id in recovery.recover(db)["requeued"]

    assert not go()  # never begun: left to the user
    audio.run()
    audio.crash("speech")
    assert not go()  # the lease still protects it
    audio.expire_lease()
    assert go()
    audio.work()
    audio.assert_finished(attempts=2, speech_calls=2)


@pytest.mark.parametrize("lost", ["queue", "worker"])
def test_automatic_recovery_of_audio_lost_before_its_first_claim(audio, lost):
    """Submitted audio is resumed although no worker ever claimed it."""
    from app import recovery

    def go():
        with SessionLocal() as db:
            return audio.job_id in recovery.recover(db)["requeued"]

    def make_idle():
        with SessionLocal.begin() as db:
            workflow = db.get(WorkflowJob, UUID(audio.job_id))
            workflow.updated_at = store.now(db) - timedelta(hours=1)

    make_idle()
    assert not go()  # never submitted: left to the user
    audio.run()
    if lost == "queue":
        audio.queue.delete(delete_jobs=True)
    else:
        audio.crash("claim")
    assert audio.progress()["attempts"] == 0
    make_idle()
    assert go()
    assert not go()  # already waiting
    audio.work()
    audio.assert_finished(attempts=1, speech_calls=1)
