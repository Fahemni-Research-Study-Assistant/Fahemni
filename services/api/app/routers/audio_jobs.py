"""Run, retry, follow and recover audio jobs (Week 4, Rama, #18).

Audio records are created through Salma's POST /papers/{paper_id}/audio-records,
which only saves the request. These endpoints start the work on the RQ worker,
retry failed requests, report progress for the player UI, and re-queue waiting
jobs after a restart.
"""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from redis.exceptions import RedisError

from app.audio import dispatch
from app.audio_models import AudioRecord
from app.models import Job
from app.routers.study import StudyDB
from app.services import workflow_store as store
from app.services.submission import mark_submitted
from app.workflow_models import WorkflowJob
from app.workflow_schemas import RetryWrite

router = APIRouter(tags=["Audio jobs"])


def _record(db, audio_id: UUID):
    record = store.require(db, AudioRecord, audio_id)
    return record, store.require(db, Job, record.job_id), store.require(db, WorkflowJob, record.job_id)


def _enqueue(jobs: list[tuple[UUID, int]]) -> list[str]:
    try:
        return [dispatch.enqueue_audio(job_id, revision) for job_id, revision in jobs]
    except RedisError as exc:
        raise HTTPException(503, "The job queue is unavailable; nothing was lost, run again.") \
            from exc


@router.post("/audio-records/{audio_id}/run")
def run_audio(audio_id: UUID, db: StudyDB):
    """Send a waiting audio request to the worker. Safe to call again."""
    _, job, workflow = _record(db, audio_id)
    if job.status == "failed":
        raise HTTPException(409, "This audio request failed; use /retry to run it again.")
    todo = [(job.job_id, workflow.revision)] if dispatch.runnable(job, workflow, store.now(db)) \
        else []
    mark_submitted(db, [job_id for job_id, _ in todo])
    db.commit()  # before talking to Redis: a lost queue can then be restored
    rq_ids = _enqueue(todo)
    return {"audio_id": str(audio_id), "job_id": str(job.job_id), "status": job.status,
            "enqueued": bool(todo), "rq_job_ids": rq_ids}


@router.post("/audio-records/{audio_id}/retry")
def retry_audio(audio_id: UUID, db: StudyDB):
    """Put a failed audio request back in the queue. Finished audio is never redone."""
    _, job, workflow = _record(db, audio_id)
    if job.status != "failed":
        raise HTTPException(409, f"Only failed audio can be retried; this one is {job.status}.")
    _, workflow = store.retry(db, job.job_id, RetryWrite(expected_revision=workflow.revision))
    todo = [(job.job_id, workflow.revision)]
    db.commit()
    rq_ids = _enqueue(todo)
    return {"audio_id": str(audio_id), "job_id": str(job.job_id), "status": "queued",
            "enqueued": True, "rq_job_ids": rq_ids}


@router.get("/audio-records/{audio_id}/progress")
def audio_progress(audio_id: UUID, db: StudyDB):
    """Job state and progress for the audio player UI."""
    record, job, workflow = _record(db, audio_id)
    cursor = workflow.cursor or {}
    done, total = cursor.get("done", 0), cursor.get("total", 0)
    if job.status == "finished":
        percent = 100
    elif job.status == "started" and total:
        percent = min(99, round(100 * done / total))  # 100 only once the audio is saved
    else:
        percent = 0
    return {
        "audio_id": str(audio_id),
        "job_id": str(job.job_id),
        "status": job.status,
        "stage": cursor.get("stage"),
        "done": done,
        "total": total,
        "percent": percent,
        "attempts": workflow.attempts,
        "synthesizer": cursor.get("synthesizer"),
        "error": job.error_message,
        "lease_expires_at": workflow.lease_expires_at,
        "content_url": f"/audio-records/{audio_id}/content"
        if record.byte_count is not None else None,
        "checked_at": datetime.now(UTC).isoformat(),
    }


@router.post("/audio-jobs/recover")
def recover_audio_jobs(db: StudyDB, limit: int = Query(500, ge=1, le=500)):
    """Re-queue audio jobs that never started or whose worker died.

    Call after a restart (or on a schedule). Safe to repeat: queued jobs are not
    queued twice, and the database lease lets only one worker run each job.
    """
    todo = dispatch.waiting_audio_jobs(db, store.now(db), limit=limit)
    mark_submitted(db, [job_id for job_id, _ in todo])
    db.commit()
    rq_ids = _enqueue(todo)
    return {"enqueued": [str(job_id) for job_id, _ in todo], "rq_job_ids": rq_ids}
