"""Put extraction jobs on the RQ queue.

Dispatching is always safe to repeat. A job that is already waiting or running
in RQ is not queued again, and if a duplicate still reaches a worker, its claim
is rejected by the database lease (workflow_store.claim) and it exits as "skipped".
"""

import os
from uuid import UUID

from redis import Redis
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job as RQJob
from rq.job import JobStatus

from app.extraction.worker import run_extraction_job

ACTIVE = {JobStatus.QUEUED, JobStatus.STARTED, JobStatus.DEFERRED, JobStatus.SCHEDULED}


def extraction_queue() -> Queue:
    # The Compose worker listens on the "default" queue.
    return Queue(
        os.getenv("EXTRACTION_QUEUE", "default"),
        connection=Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")),
    )


def enqueue_extraction(job_id: UUID, revision: int) -> str:
    """Enqueue one paper's job unless it is already waiting; returns the RQ job ID."""
    queue = extraction_queue()
    rq_id = f"extraction-{job_id}-r{revision}"
    try:
        if RQJob.fetch(rq_id, connection=queue.connection).get_status() in ACTIVE:
            return rq_id
    except NoSuchJobError:
        pass
    queue.enqueue(
        run_extraction_job,
        str(job_id),
        job_id=rq_id,
        job_timeout=int(os.getenv("EXTRACTION_JOB_TIMEOUT", "3600")),
        result_ttl=24 * 3600,
        failure_ttl=7 * 24 * 3600,
    )
    return rq_id
