"""Put audio jobs on the RQ queue, and find waiting ones after a restart.

Dispatching is always safe to repeat. A job already waiting in RQ is not queued
again; if a duplicate still reaches a worker, the database lease rejects its claim
and it exits as "skipped". The database decides whether a job was abandoned: RQ can
keep calling a job "started" long after its worker died.
"""

import os
from datetime import datetime
from itertools import count
from uuid import UUID

from redis import Redis
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job as RQJob
from rq.job import JobStatus
from sqlalchemy import or_, select

from app.audio.worker import run_audio_job
from app.models import Job
from app.workflow_models import WorkflowJob

WAITING = {JobStatus.DEFERRED, JobStatus.SCHEDULED}
TAKEN = {JobStatus.QUEUED, JobStatus.STARTED}  # by a worker, if no longer in the queue


def audio_queue() -> Queue:
    # The Compose worker listens on the "default" queue.
    return Queue(
        os.getenv("AUDIO_QUEUE", "default"),
        connection=Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")),
    )


def enqueue_audio(job_id: UUID, revision: int) -> str:
    """Enqueue one audio job unless it is already waiting; returns the RQ job ID.

    A claim raises the revision. So if the RQ job for the current revision has left the
    queue, a worker took it but has not claimed it: it is about to, or it died first.
    A second copy is queued in case it died.
    """
    queue = audio_queue()
    base = rq_id = f"audio-{job_id}-r{revision}"
    for copy in count(2):
        try:
            status = RQJob.fetch(rq_id, connection=queue.connection).get_status()
        except NoSuchJobError:
            break
        if status in WAITING or queue.get_job_position(rq_id) is not None:
            return rq_id
        if status not in TAKEN:
            break
        rq_id = f"{base}-{copy}"
    queue.enqueue(
        run_audio_job,
        str(job_id),
        job_id=rq_id,
        job_timeout=int(os.getenv("AUDIO_JOB_TIMEOUT", "3600")),
        result_ttl=24 * 3600,
        failure_ttl=7 * 24 * 3600,
    )
    return rq_id


def runnable(job: Job, workflow: WorkflowJob, instant: datetime) -> bool:
    """Queued jobs, and started jobs whose worker died (expired lease)."""
    if job.status == "queued":
        return True
    return (job.status == "started" and workflow.lease_expires_at is not None
            and workflow.lease_expires_at <= instant)


def waiting_audio_jobs(db, instant: datetime, limit: int = 500) -> list[tuple[UUID, int]]:
    """Audio jobs a worker should pick up: never started, or abandoned by a dead worker."""
    rows = db.execute(
        select(Job.job_id, WorkflowJob.revision)
        .join(WorkflowJob, Job.job_id == WorkflowJob.job_id)
        .where(
            Job.job_type == "audio",
            or_(
                Job.status == "queued",
                (Job.status == "started") & (WorkflowJob.lease_expires_at <= instant),
            ),
        )
        .order_by(Job.created_at, Job.job_id)
        .limit(limit)
    ).all()
    return [(job_id, revision) for job_id, revision in rows]
