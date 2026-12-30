"""Run, stop, retry and follow extraction batches (Week 3, Rama, #13).

Batches and their per-paper jobs are created through Salma's
POST /collections/{collection_id}/batches. These endpoints start the work on the
RQ worker, retry failed papers and report progress for the UI.
"""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException
from redis.exceptions import RedisError
from sqlalchemy import select

from app.extraction import dispatch
from app.extraction.builder import field_limit_problem
from app.models import Job
from app.routers.study import StudyDB
from app.services import workflow_store as store
from app.services.submission import mark_submitted
from app.workflow_models import BatchRun, WorkflowJob
from app.workflow_schemas import RetryWrite

router = APIRouter(tags=["Batch extraction runs"])


def _batch(db, collection_id: UUID, batch_id: UUID) -> BatchRun:
    store.require_collection(db, collection_id)
    batch = store.require(db, BatchRun, batch_id)
    if batch.collection_id != collection_id:
        raise HTTPException(404, "Batch does not belong to this collection.")
    return batch


def _pairs(db, batch: BatchRun):
    return db.execute(
        select(Job, WorkflowJob)
        .join(WorkflowJob, Job.job_id == WorkflowJob.job_id)
        .where(WorkflowJob.batch_id == batch.batch_id)
        .order_by(Job.created_at, Job.job_id)
    ).all()


def _runnable(job: Job, workflow: WorkflowJob, instant: datetime) -> bool:
    """Queued jobs, and started jobs whose worker died (expired lease)."""
    if job.status == "queued":
        return True
    return (job.status == "started" and workflow.lease_expires_at is not None
            and workflow.lease_expires_at <= instant)


def _require_supported_fields(batch: BatchRun) -> None:
    """Reject unusable batches before any paper is started or retried."""
    if not batch.fields:
        raise HTTPException(409, "This batch has no requested fields; create a new batch.")
    if problem := field_limit_problem(batch.fields):
        raise HTTPException(422, problem)


def _enqueue(job_ids: list[tuple[UUID, int]]) -> list[str]:
    try:
        return [dispatch.enqueue_extraction(job_id, revision) for job_id, revision in job_ids]
    except RedisError as exc:
        raise HTTPException(503, "The job queue is unavailable; nothing was lost, run again.") \
            from exc


@router.post("/collections/{collection_id}/batches/{batch_id}/run")
def run_batch(collection_id: UUID, batch_id: UUID, db: StudyDB):
    """Send every waiting paper of the batch to the worker. Safe to call again."""
    batch = _batch(db, collection_id, batch_id)
    _require_supported_fields(batch)
    instant = store.now(db)
    todo = [(job.job_id, wf.revision) for job, wf in _pairs(db, batch)
            if _runnable(job, wf, instant)]
    mark_submitted(db, [job_id for job_id, _ in todo])
    db.commit()  # before talking to Redis: a lost queue can then be restored
    rq_ids = _enqueue(todo)
    return {"batch_id": str(batch_id), "enqueued": [str(j) for j, _ in todo],
            "rq_job_ids": rq_ids}


@router.post("/collections/{collection_id}/batches/{batch_id}/retry-failed")
def retry_failed(collection_id: UUID, batch_id: UUID, db: StudyDB):
    """Put failed papers back in the queue; finished papers are never redone."""
    batch = _batch(db, collection_id, batch_id)
    _require_supported_fields(batch)
    retried = []
    for job, wf in _pairs(db, batch):
        if job.status == "failed":
            _, workflow = store.retry(db, job.job_id, RetryWrite(expected_revision=wf.revision))
            retried.append((job.job_id, workflow.revision))
    db.commit()
    rq_ids = _enqueue(retried)
    return {"batch_id": str(batch_id), "retried": [str(j) for j, _ in retried],
            "rq_job_ids": rq_ids}


@router.post("/collections/{collection_id}/batches/{batch_id}/stop")
def stop_batch(collection_id: UUID, batch_id: UUID, db: StudyDB):
    """Cancel the papers that are not being read yet. Answers that exist are kept."""
    batch = _batch(db, collection_id, batch_id)
    cancelled = store.stop_batch(db, batch)
    db.commit()
    return {"batch_id": str(batch_id), "cancelled": [str(p) for p in cancelled]}


@router.get("/collections/{collection_id}/batches/{batch_id}/progress")
def batch_progress(collection_id: UUID, batch_id: UUID, db: StudyDB):
    """Batch and per-paper progress for the progress UI."""
    batch = _batch(db, collection_id, batch_id)
    pairs = _pairs(db, batch)
    counts = {key: 0 for key in ("queued", "started", "finished", "failed")}
    papers = []
    for job, wf in pairs:
        counts[job.status] += 1
        cursor = wf.cursor or {}
        papers.append({
            "job_id": str(job.job_id),
            "paper_id": str(job.paper_id),
            "status": job.status,
            "attempts": wf.attempts,
            "stage": cursor.get("stage"),
            "warnings": cursor.get("warnings", []),
            "error": job.error_message,
            "extraction_id": (wf.result or {}).get("extraction_id"),
        })
    total = len(pairs)
    done = counts["finished"] + counts["failed"]
    return {
        "batch_id": str(batch_id),
        "fields": batch.fields,
        "total": total,
        "counts": counts,
        "percent_done": round(100 * done / total) if total else 0,
        "complete": total > 0 and done == total,
        "papers": papers,
        "checked_at": datetime.now(UTC).isoformat(),
    }
