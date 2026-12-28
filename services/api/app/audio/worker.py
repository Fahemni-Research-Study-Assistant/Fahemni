"""Background worker for one audio request.

Audio records and their durable jobs are created by Salma's
POST /papers/{paper_id}/audio-records (#19). This worker follows the same job
protocol as the Week 3 extraction worker (app/services/workflow_store.py):

    claim -> checkpoint "synthesizing" (+ progress) -> synthesize
          -> checkpoint "synthesized" -> complete (audio file + transcript)
                    \\-> fail (+ retry at once if temporary) -> wait -> claim again

- The input is read from the saved record, so a restarted worker needs nothing
  from memory.
- The speech call runs outside database transactions. While it runs, a
  heartbeat renews the lease and saves the latest progress.
- Audio bytes are too large for the 32 KiB checkpoint, so a crash before
  completion repeats the speech call. The completion itself is atomic.
- An unavailable speech engine is retried automatically (AUDIO_MAX_ATTEMPTS);
  other problems fail at once and can be retried by the user.
"""

import os
import time
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.audio.synth import (
    AudioInput,
    SynthesisError,
    SynthesisUnavailableError,
    get_synthesizer,
)

# The lease heartbeat and transaction helpers are shared with the Week 3 worker.
from app.extraction.worker import (
    _current_rq_id,
    _default_session,
    _Heartbeat,
    _sanitize,
    _transaction,
)
from app.workflow_models import WorkflowJob
from app.workflow_schemas import CheckpointWrite, ClaimWrite, FailWrite, RetryWrite


def _setting(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def max_attempts() -> int:
    return max(1, _setting("AUDIO_MAX_ATTEMPTS", 3))


def retry_delays() -> list[int]:
    base = _setting("AUDIO_RETRY_DELAY", 10)
    return [base * (3 ** i) for i in range(max_attempts())]  # 10s, 30s, 90s ...


def lease_seconds(synthesizer) -> int:
    timeout = int(getattr(synthesizer, "timeout", 600))
    return min(3600, max(300, timeout + 120))


def heartbeat_seconds(lease: int) -> float:
    """Persist audio progress frequently while renewing the job lease."""
    return float(
        os.getenv("AUDIO_HEARTBEAT_SECONDS", min(lease / 3, 2.0))
    )


class _Lost(Exception):
    """Another worker owns the job now (lease expired or retried)."""


def _load(db, job_uuid: UUID):
    """The audio record for this job and its input, or 404 if it is not an audio job."""
    from app.audio_models import AudioRecord, AudioSource

    record = db.scalar(select(AudioRecord).where(AudioRecord.job_id == job_uuid))
    if record is None:
        raise HTTPException(404, "No audio record belongs to this job.")
    sources = db.scalars(
        select(AudioSource)
        .where(AudioSource.audio_id == record.audio_id)
        .order_by(AudioSource.position)
    ).all()
    request = AudioInput(
        kind=record.kind,
        podcast_mode=record.podcast_mode,
        text=record.input_text,
        sources=[source.text for source in sources],
        generation=dict(record.generation or {}),
    )
    return record.audio_id, request


def run_once(job_id: str, synthesizer, session_factory, allow_retry: bool = False) -> dict:
    """One claim of the job. Returns {"status": finished|failed|retry|skipped|lost, ...}.

    "retry" is only returned for temporary errors when `allow_retry` is true.
    """
    from app.services import audio_store
    from app.services import workflow_store as store

    job_uuid = UUID(str(job_id))
    lease = lease_seconds(synthesizer)
    try:
        with _transaction(session_factory) as db:
            audio_id, request = _load(db, job_uuid)
            _, workflow = store.claim(
                db, job_uuid, ClaimWrite(lease_seconds=lease, worker_job_id=_current_rq_id())
            )
            token, revision = workflow.owner_token, workflow.revision
    except HTTPException as exc:
        return {"status": "skipped", "reason": str(exc.detail)}

    cursor = {
        "stage": "synthesizing",
        "done": 0,
        "total": len(request.sources),
        "synthesizer": synthesizer.name,
    }

    def write(action, payload):
        nonlocal revision
        try:
            with _transaction(session_factory) as db:
                _, wf = getattr(store, action)(db, job_uuid, payload)
                revision = wf.revision
        except HTTPException as exc:
            if exc.status_code == 409:
                raise _Lost(str(exc.detail)) from exc
            raise

    def save_progress():
        write("checkpoint", CheckpointWrite(owner_token=token, expected_revision=revision,
                                            cursor=dict(cursor), lease_seconds=lease))

    def fail(exc: Exception, transient: bool) -> dict:
        """Mark the job failed, or put it straight back in the queue for a retry.

        Both steps share one transaction: a job that only waits for its retry never looks
        failed, and if this worker dies during the wait, recovery still finds the job.
        """
        again = transient and allow_retry
        try:
            with _transaction(session_factory) as db:
                _, wf = store.fail(db, job_uuid, FailWrite(
                    owner_token=token, expected_revision=revision, error_message=_sanitize(exc)))
                if again:
                    _, wf = store.retry(db, job_uuid, RetryWrite(expected_revision=wf.revision))
                attempts = wf.attempts
        except HTTPException as lost:
            if lost.status_code != 409:
                raise
            return {"status": "lost", "reason": str(lost.detail)}
        return {"status": "retry" if again else "failed", "error": _sanitize(exc),
                "attempts": attempts}

    def report(done: int, total: int):  # called by the synthesizer; saved by the heartbeat
        cursor["done"], cursor["total"] = done, total

    try:
        save_progress()
        with _Heartbeat(save_progress, heartbeat_seconds(lease)) as beat:
            try:
                speech = synthesizer.synthesize(request, report)
            except SynthesisError:
                raise
            except Exception as exc:
                raise SynthesisError(f"Speech generation crashed: {exc}") from exc
        if beat.error is not None:
            raise _Lost(str(getattr(beat.error, "detail", beat.error))) from beat.error

        cursor.update({"stage": "synthesized", "done": cursor["total"],
                       "media_type": speech.media_type, "byte_count": len(speech.audio),
                       "segments": len(speech.segments)})
        save_progress()

        from app.audio_schemas import AudioComplete

        completion = AudioComplete(owner_token=token, expected_revision=revision,
                                   transcript=speech.transcript, segments=speech.segments)
        with _transaction(session_factory) as db:
            record = audio_store.complete_record(
                db, audio_id, completion, speech.audio, speech.media_type)
            attempts = db.get(WorkflowJob, job_uuid).attempts
        return {"status": "finished", "audio_id": str(audio_id),
                "content_url": f"/audio-records/{record.audio_id}/content",
                "attempts": attempts}
    except _Lost as lost:
        return {"status": "lost", "reason": str(lost)}
    except SynthesisUnavailableError as exc:  # engine down or busy: may work next time
        return fail(exc, transient=True)
    except (SynthesisError, ValidationError, HTTPException) as exc:
        # Bad input, invalid transcript/audio, or changed source: retrying will not help.
        # A 409 here can also mean the job was taken over; fail() then reports "lost".
        return fail(exc, transient=False)


def run_audio_job(job_id: str, synthesizer=None, session_factory=None, sleep=time.sleep) -> dict:
    """RQ entry point: run one audio request, retrying temporary failures with backoff."""
    session_factory = session_factory or _default_session
    synthesizer = synthesizer or get_synthesizer()
    delays = retry_delays()

    attempts = max_attempts()
    for attempt in range(attempts):
        outcome = run_once(job_id, synthesizer, session_factory,
                           allow_retry=attempt < attempts - 1)
        if outcome["status"] != "retry":
            return outcome
        sleep(delays[min(attempt, len(delays) - 1)])  # the job is queued meanwhile
    return outcome
