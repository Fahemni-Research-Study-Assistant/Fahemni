"""Resume interrupted batches and audio jobs without anyone pressing "run" (#28).

A small process that looks at the database every minute (Compose service `recovery`):

    python -m app.recovery            # keep watching
    python -m app.recovery --once     # one round, then stop

It puts a job back on the queue when
- its worker died: the job is "started", but its lease has expired; or
- it is "queued", it was submitted ("run" was pressed) or work on it or its batch had
  begun, and nothing has happened for a while (for example Redis lost its queue).

It leaves alone
- a batch or audio request that was created but never submitted: that is the user's decision;
- a paper that is only waiting for its automatic retry.

A job whose worker keeps dying is marked failed after RECOVERY_MAX_ATTEMPTS, so one bad
paper cannot restart forever. Running this twice, or next to the "run" button, is safe:
queued jobs are not queued again, and the database lease lets one worker run each job.
"""

import argparse
import logging
import os
import signal
import sys
import time
from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from redis.exceptions import RedisError
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError

from app.audio import worker as audio_worker
from app.audio.dispatch import audio_queue, enqueue_audio
from app.extraction import dispatch
from app.extraction.worker import retry_delays
from app.models import Job
from app.services import workflow_store as store
from app.workflow_models import WorkflowJob
from app.workflow_schemas import ClaimWrite, FailWrite

log = logging.getLogger("fahemni.recovery")
LIMIT = 500  # jobs per round; the rest follow in the next one
GAVE_UP = ("The worker stopped {attempts} times while working on this. "
           "It was not started again automatically; use retry to try once more.")


def max_attempts() -> int:
    return max(1, int(os.getenv("RECOVERY_MAX_ATTEMPTS", "6")))


def idle_seconds() -> int:
    """Longer than any wait between automatic retries, so those are not disturbed."""
    return max(*retry_delays(), *audio_worker.retry_delays()) + 60


def interrupted_jobs(db, batch_id: UUID | None = None) -> list[tuple[Job, WorkflowJob]]:
    """Jobs that nobody is working on although they were submitted or had begun."""
    instant = store.now(db)
    begun = select(WorkflowJob.batch_id).where(
        WorkflowJob.batch_id.is_not(None), WorkflowJob.attempts > 0)
    query = (
        select(Job, WorkflowJob)
        .join(WorkflowJob, Job.job_id == WorkflowJob.job_id)
        .where(
            Job.job_type.in_(("extraction", "audio")),
            or_(
                and_(Job.status == "started", WorkflowJob.lease_expires_at <= instant),
                and_(
                    Job.status == "queued",
                    WorkflowJob.updated_at <= instant - timedelta(seconds=idle_seconds()),
                    # Until a worker claims a job, worker_job_id holds the mark of
                    # services/submission.py.
                    or_(Job.worker_job_id.is_not(None), WorkflowJob.attempts > 0,
                        WorkflowJob.batch_id.in_(begun)),
                ),
            ),
        )
        .order_by(Job.created_at, Job.job_id)
        .limit(LIMIT)
    )
    if batch_id is not None:
        query = query.where(WorkflowJob.batch_id == batch_id)
    return [(job, workflow) for job, workflow in db.execute(query).all()]


def _give_up(db, job: Job, workflow: WorkflowJob) -> bool:
    """End an abandoned job as failed, through the normal claim and fail steps."""
    message = GAVE_UP.format(attempts=workflow.attempts)
    try:
        with db.begin_nested():
            _, claimed = store.claim(db, job.job_id, ClaimWrite(lease_seconds=30))
            store.fail(db, job.job_id, FailWrite(
                owner_token=claimed.owner_token, expected_revision=claimed.revision,
                error_message=message))
    except HTTPException:  # somebody else took it in the meantime
        return False
    return True


def recover(db, batch_id: UUID | None = None) -> dict[str, list[str]]:
    """One round. Returns the job IDs that were put back on the queue, or given up."""
    todo, failed = [], []
    for job, workflow in interrupted_jobs(db, batch_id):
        if job.status == "started" and workflow.attempts >= max_attempts():
            if _give_up(db, job, workflow):
                failed.append(str(job.job_id))
        else:
            todo.append((job.job_id, workflow.revision, job.job_type))
    db.commit()  # end the transaction before talking to Redis
    if not todo:
        return {"requeued": [], "failed": failed}
    # In a long batch many papers simply wait for their turn; those are not reported.
    in_line = {*dispatch.extraction_queue().job_ids, *audio_queue().job_ids}
    requeued = []
    for job_id, revision, job_type in todo:
        enqueue = enqueue_audio if job_type == "audio" else dispatch.enqueue_extraction
        if enqueue(job_id, revision) not in in_line:
            requeued.append(str(job_id))
    return {"requeued": requeued, "failed": failed}


def run_round(session_factory, batch_id: UUID | None = None) -> bool:
    """recover() that survives a database or Redis outage; the next round tries again."""
    try:
        with session_factory() as db:
            result = recover(db, batch_id)
    except (SQLAlchemyError, RedisError) as exc:  # their text may hold SQL or passwords
        log.warning("Skipped this round: %s.", type(exc).__name__)
        return False
    if result["requeued"] or result["failed"]:
        log.info("Interrupted jobs: %d put back on the queue, %d given up.",
                 len(result["requeued"]), len(result["failed"]))
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Resume interrupted jobs (#28)")
    parser.add_argument("--once", action="store_true", help="one round, then stop")
    parser.add_argument("--interval", type=float,
                        default=float(os.getenv("RECOVERY_INTERVAL", "60")),
                        help="seconds between rounds (default 60)")
    parser.add_argument("--batch", type=UUID, help="only this batch")
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("the interval must be greater than 0")

    from app.database import SessionLocal

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # `docker compose stop`
    if args.once:
        sys.exit(0 if run_round(SessionLocal, args.batch) else 1)
    log.info("Watching for interrupted jobs every %g s.", args.interval)
    while True:
        run_round(SessionLocal, args.batch)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
