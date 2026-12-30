"""Week 4 demo: an audio request through the real Redis queue and an RQ worker.

Uploads a PDF, saves a read-aloud request for its first page (Salma's API),
starts it with POST /audio-records/{id}/run, lets an RQ worker process the queue,
then prints progress and saves the audio. The speech engine is the silent fake
unless AUDIO_SYNTHESIZER names a real one.

Needs PostgreSQL (DATABASE_URL, migrations applied) and Redis (REDIS_URL).
Run from services/api:
    python -m scripts.audio_job_demo tests/fixtures/sample_concept_paper.pdf --out demo.wav
    python -m scripts.audio_job_demo paper.pdf --fail-first 1      # automatic retry
    python -m scripts.audio_job_demo paper.pdf --simulate-crash    # dead worker recovered
"""

import argparse
import os
import sys
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

from app.accounts import skip_accounts
from app.audio import dispatch
from app.database import SessionLocal
from app.main import app
from app.models import Passage
from app.services import workflow_store as store
from app.workflow_models import WorkflowJob
from app.workflow_schemas import ClaimWrite
from fastapi.testclient import TestClient
from rq.timeouts import TimerDeathPenalty
from rq.worker import SimpleWorker


class DemoWorker(SimpleWorker):
    """Runs jobs in-process with a timer timeout, so it also works on Windows."""

    death_penalty_class = TimerDeathPenalty


def main():
    parser = argparse.ArgumentParser(description="Audio job demo (Week 4, #18)")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--fail-first", type=int, default=0,
                        help="make the fake engine fail this many times first")
    parser.add_argument("--simulate-crash", action="store_true",
                        help="claim the job as a worker that then dies, and recover it")
    parser.add_argument("--out", type=Path, help="save the finished audio here")
    args = parser.parse_args()
    os.environ["AUDIO_FAKE_FAIL_FIRST"] = str(args.fail_first)
    os.environ.setdefault("AUDIO_RETRY_DELAY", "1")

    skip_accounts(app)
    client = TestClient(app)

    def call(method, url, **kwargs):
        response = client.request(method, url, **kwargs)
        if response.status_code >= 400:
            sys.exit(f"{method} {url} failed ({response.status_code}): {response.text}")
        return response.json()

    paper = call("POST", "/papers",
                 files={"file": (args.pdf.name, args.pdf.read_bytes(), "application/pdf")})
    with SessionLocal() as db:
        page = db.query(Passage).filter_by(paper_id=UUID(paper["paper_id"]), page_number=1).one()
        text, source_id = page.text, page.source_id
    end = min(len(text), 300)
    record = call("POST", f"/papers/{paper['paper_id']}/audio-records", json={
        "request_key": uuid4().hex, "kind": "read_aloud", "source_kind": "selection",
        "text": text[:end],
        "sources": [{"page_number": 1, "source_id": source_id, "start_offset": 0,
                     "end_offset": end}],
        "generation": {"voice": "demo"},
    })
    audio_id = record["audio_id"]
    print(f"Audio request {audio_id} saved, job {record['job_id']}: {record['job']['status']}")

    if args.simulate_crash:
        with SessionLocal() as db:
            store.claim(db, UUID(record["job_id"]), ClaimWrite(worker_job_id="crashed-worker"))
            db.get(WorkflowJob, UUID(record["job_id"])).lease_expires_at = \
                store.now(db) - timedelta(seconds=1)
            db.commit()
        print("A worker claimed the job and died; its lease has expired.")
        recovered = call("POST", "/audio-jobs/recover")
        print(f"Recover after restart: re-queued {len(recovered['enqueued'])} job(s)")
    else:
        started = call("POST", f"/audio-records/{audio_id}/run")
        print(f"Run: enqueued={started['enqueued']} as {started['rq_job_ids']}")
        again = call("POST", f"/audio-records/{audio_id}/run")
        print(f"Run again: enqueued={again['enqueued']} (not queued twice)")

    queue = dispatch.audio_queue()
    DemoWorker([queue], connection=queue.connection).work(burst=True)

    progress = call("GET", f"/audio-records/{audio_id}/progress")
    print(f"Progress: {progress['status']}, stage {progress['stage']}, {progress['percent']}%, "
          f"attempts {progress['attempts']}, generator {progress['synthesizer']}")
    if progress["error"]:
        print(f"Error: {progress['error']}")
    if progress["content_url"]:
        audio = client.get(progress["content_url"])
        print(f"Audio: {len(audio.content)} bytes, {audio.headers['content-type']}")
        if args.out:
            args.out.write_bytes(audio.content)
            print(f"Saved to {args.out}")


if __name__ == "__main__":
    main()
