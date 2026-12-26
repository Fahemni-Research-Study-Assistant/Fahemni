"""Audio job orchestration against the test database (#18).

The speech engine is faked and Redis is not needed: enqueueing is replaced by a
recorder, and the worker is called directly, as the RQ worker would.
Covers: success and saved audio, progress, automatic retry, user retry after
giving up, permanent failures, a second worker, a dead worker's job recovered
after a restart, and lease renewal during slow speech generation.
"""

import time
from contextlib import contextmanager
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from app.audio import dispatch, worker
from app.audio.synth import FakeSynthesizer, SpeechResult, SynthesisError, silent_wav
from app.models import Paper, Passage
from app.services import workflow_store as store
from app.workflow_models import WorkflowJob
from app.workflow_schemas import ClaimWrite
from redis.exceptions import RedisError
from app.audio.worker import heartbeat_seconds

PAGES = ["Gradient descent lowers the loss step by step.",
         "The learning rate sets the size of each step."]


@pytest.fixture
def session(db):
    @contextmanager
    def factory():
        yield db

    return factory


@pytest.fixture
def queued(monkeypatch):
    """Record enqueue calls instead of talking to Redis."""
    calls = []

    def fake_enqueue(job_id, revision):
        calls.append((str(job_id), revision))
        return f"audio-{job_id}-r{revision}"

    monkeypatch.setattr(dispatch, "enqueue_audio", fake_enqueue)
    return calls


@pytest.fixture
def paper(db):
    record = Paper(filename="audio-jobs.pdf", page_count=len(PAGES))
    db.add(record)
    db.flush()
    for number, text in enumerate(PAGES, start=1):
        db.add(Passage(paper_id=record.paper_id, passage_number=number, page_number=number,
                       source_id=f"{record.paper_id}:p{number}", text=text))
    db.commit()
    return record


def create(client, paper, pages=(1,), kind="read_aloud"):
    sources = [{"page_number": n, "source_id": f"{paper.paper_id}:p{n}", "start_offset": 0,
                "end_offset": len(PAGES[n - 1])} for n in pages]
    payload = {
        "request_key": uuid4().hex,
        "kind": kind,
        "source_kind": "selection" if len(pages) == 1 else "section",
        "text": "\n".join(PAGES[n - 1] for n in pages),
        "sources": sources,
        "generation": {"voice": "test-voice"},
    }
    if kind == "podcast":
        payload["podcast_mode"] = "summary"
    response = client.post(f"/papers/{paper.paper_id}/audio-records", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def run(record, session, synthesizer=None):
    return worker.run_audio_job(record["job_id"], synthesizer or FakeSynthesizer(), session,
                                sleep=lambda s: None)


def progress(client, record):
    response = client.get(f"/audio-records/{record['audio_id']}/progress")
    assert response.status_code == 200, response.text
    return response.json()


def test_run_enqueues_a_waiting_request_once(client, paper, queued):
    record = create(client, paper)
    response = client.post(f"/audio-records/{record['audio_id']}/run")

    assert response.status_code == 200, response.text
    assert response.json()["enqueued"] is True
    assert queued == [(record["job_id"], record["job"]["revision"])]
    assert progress(client, record)["status"] == "queued"


def test_worker_saves_playable_audio_and_transcript(client, paper, session):
    record = create(client, paper)
    outcome = run(record, session)

    assert outcome["status"] == "finished" and outcome["attempts"] == 1
    saved = client.get(f"/audio-records/{record['audio_id']}").json()
    assert saved["transcript"] == PAGES[0]
    assert saved["segments"][0]["source_positions"] == [0]
    assert saved["job"]["status"] == "finished"
    audio = client.get(outcome["content_url"])
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/wav"
    assert audio.content[:4] == b"RIFF"


def test_progress_reports_every_source_and_the_generator(client, paper, session):
    record = create(client, paper, pages=(1, 2))
    assert progress(client, record)["percent"] == 0

    run(record, session)
    report = progress(client, record)
    assert report["status"] == "finished" and report["percent"] == 100
    assert (report["done"], report["total"]) == (2, 2)
    assert report["stage"] == "synthesized"
    assert report["synthesizer"] == "fake-silent"
    assert report["content_url"] == f"/audio-records/{record['audio_id']}/content"


def test_finished_audio_is_not_run_again(client, paper, session, queued):
    record = create(client, paper)
    run(record, session)

    response = client.post(f"/audio-records/{record['audio_id']}/run")
    assert response.json()["enqueued"] is False and queued == []
    assert run(record, session)["status"] == "skipped"
    assert client.post(f"/audio-records/{record['audio_id']}/retry").status_code == 409


def test_temporary_engine_failure_is_retried_automatically(client, paper, session):
    record = create(client, paper)
    fake = FakeSynthesizer(fail_first=1)
    outcome = run(record, session, fake)

    assert outcome["status"] == "finished"
    assert outcome["attempts"] == 2 and fake.calls == 2


def test_user_retry_after_automatic_retries_give_up(client, paper, session, queued, monkeypatch):
    monkeypatch.setenv("AUDIO_MAX_ATTEMPTS", "2")
    record = create(client, paper)
    outcome = run(record, session, FakeSynthesizer(fail_first=2))

    assert outcome["status"] == "failed" and "unavailable" in outcome["error"]
    report = progress(client, record)
    assert report["status"] == "failed" and report["attempts"] == 2 and report["error"]
    assert client.post(f"/audio-records/{record['audio_id']}/run").status_code == 409

    retried = client.post(f"/audio-records/{record['audio_id']}/retry")
    assert retried.status_code == 200, retried.text
    assert len(queued) == 1 and progress(client, record)["status"] == "queued"
    assert run(record, session)["status"] == "finished"
    assert progress(client, record)["attempts"] == 3


def test_permanent_errors_fail_at_once(client, paper, session):
    class Broken(FakeSynthesizer):
        def synthesize(self, request, progress):
            self.calls += 1
            raise SynthesisError("Voice 'test-voice' does not exist.")

    class Crashing(FakeSynthesizer):
        def synthesize(self, request, progress):
            raise ValueError("division by zero")

    broken = Broken()
    first = run(create(client, paper), session, broken)
    assert first["status"] == "failed" and broken.calls == 1 and first["attempts"] == 1
    assert "does not exist" in first["error"]

    second = run(create(client, paper), session, Crashing())
    assert second["status"] == "failed" and "crashed" in second["error"]


def test_invalid_transcript_is_rejected_by_storage(client, paper, session):
    """A read-aloud transcript that differs from the input is never saved."""
    class Paraphrasing(FakeSynthesizer):
        def synthesize(self, request, progress):
            return SpeechResult(silent_wav(100), "audio/wav",
                                [{"text": "Something else entirely.", "source_positions": [0]}])

    record = create(client, paper)
    outcome = run(record, session, Paraphrasing())
    assert outcome["status"] == "failed" and "must match" in outcome["error"]
    assert client.get(f"/audio-records/{record['audio_id']}").json()["transcript"] is None


def test_podcast_records_run_through_the_same_pipeline(client, paper, session):
    record = create(client, paper, kind="podcast")
    outcome = run(record, session)
    assert outcome["status"] == "finished", outcome

    saved = client.get(f"/audio-records/{record['audio_id']}")
    assert saved.status_code == 200
    payload = saved.json()
    assert payload["transcript"] == PAGES[0]
    assert payload["segments"][0]["evidence"] == [
        {"source_position": 0, "quote": PAGES[0]}
    ]


def test_second_worker_on_the_same_job_is_skipped(client, paper, session, db):
    record = create(client, paper)
    store.claim(db, UUID(record["job_id"]), ClaimWrite())
    db.commit()
    assert run(record, session)["status"] == "skipped"


def test_unknown_job_is_skipped(session):
    assert run({"job_id": str(uuid4())}, session)["status"] == "skipped"


def test_job_of_a_dead_worker_is_recovered_after_restart(client, paper, session, db, queued):
    waiting = create(client, paper)
    abandoned = create(client, paper)
    # A worker claims the job, then dies: its lease runs out with the job "started".
    store.claim(db, UUID(abandoned["job_id"]), ClaimWrite())
    state = db.get(WorkflowJob, UUID(abandoned["job_id"]))
    state.lease_expires_at = store.now(db) - timedelta(minutes=1)
    db.commit()

    response = client.post("/audio-jobs/recover")
    assert response.status_code == 200, response.text
    assert {waiting["job_id"], abandoned["job_id"]} <= set(response.json()["enqueued"])

    outcome = run(abandoned, session)
    assert outcome["status"] == "finished" and outcome["attempts"] == 2
    assert abandoned["job_id"] not in client.post("/audio-jobs/recover").json()["enqueued"]


def test_running_job_with_a_live_lease_is_not_recovered(client, paper, db, queued):
    record = create(client, paper)
    store.claim(db, UUID(record["job_id"]), ClaimWrite())
    db.commit()
    assert record["job_id"] not in client.post("/audio-jobs/recover").json()["enqueued"]
    assert client.post(f"/audio-records/{record['audio_id']}/run").json()["enqueued"] is False


def test_heartbeat_saves_progress_during_slow_generation(client, paper, session, db, monkeypatch):
    """Speech longer than the lease must not lose the job, and progress stays visible."""
    monkeypatch.setenv("AUDIO_HEARTBEAT_SECONDS", "0.05")
    saved = []
    real_checkpoint = store.checkpoint

    def spy(db, job_id, payload):
        saved.append(payload.cursor["done"])
        return real_checkpoint(db, job_id, payload)

    monkeypatch.setattr(store, "checkpoint", spy)

    class Slow(FakeSynthesizer):
        def synthesize(self, request, progress):
            progress(1, 2)
            time.sleep(0.3)  # several heartbeats happen here
            return super().synthesize(request, progress)

    record = create(client, paper, pages=(1, 2))
    assert run(record, session, Slow())["status"] == "finished"
    assert saved[0] == 0 and 1 in saved  # the heartbeat saved the halfway progress
    # claim + first checkpoint + heartbeats + final checkpoint + completion
    assert db.get(WorkflowJob, UUID(record["job_id"])).revision > 5


def test_queue_unavailable_returns_503(client, paper, monkeypatch):
    def down(job_id, revision):
        raise RedisError("connection refused")

    monkeypatch.setattr(dispatch, "enqueue_audio", down)
    record = create(client, paper)
    response = client.post(f"/audio-records/{record['audio_id']}/run")
    assert response.status_code == 503
    assert client.get(f"/audio-records/{record['audio_id']}").json()["job"]["status"] == "queued"


def test_missing_record_returns_404(client):
    assert client.get(f"/audio-records/{uuid4()}/progress").status_code == 404
    assert client.post(f"/audio-records/{uuid4()}/run").status_code == 404

def test_audio_heartbeat_defaults_to_two_seconds(monkeypatch):
    monkeypatch.delenv("AUDIO_HEARTBEAT_SECONDS", raising=False)

    assert heartbeat_seconds(720) == 2.0
    assert heartbeat_seconds(300) == 2.0


def test_audio_heartbeat_respects_environment_override(monkeypatch):
    monkeypatch.setenv("AUDIO_HEARTBEAT_SECONDS", "0.05")

    assert heartbeat_seconds(720) == 0.05