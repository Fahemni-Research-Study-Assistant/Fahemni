"""Put extraction jobs on the RQ queue.

Dispatching is always safe to repeat. A job that is already waiting in RQ is not
queued again, and if a duplicate still reaches a worker, its claim is rejected by
the database lease (workflow_store.claim) and it exits as "skipped".
"""

import os
from itertools import count
from uuid import UUID

from redis import Redis
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job as RQJob
from rq.job import JobStatus

from app.extraction.worker import run_extraction_job

WAITING = {JobStatus.DEFERRED, JobStatus.SCHEDULED}
TAKEN = {JobStatus.QUEUED, JobStatus.STARTED}  # by a worker, if no longer in the queue


def extraction_queue() -> Queue:
    # The Compose worker listens on the "default" queue.
    return Queue(
        os.getenv("EXTRACTION_QUEUE", "default"),
        connection=Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")),
    )


def enqueue_extraction(job_id: UUID, revision: int) -> str:
    """Enqueue one paper's job unless it is already waiting; returns the RQ job ID.

    A claim raises the revision. So if the RQ job for the current revision has left the
    queue, a worker took it but has not claimed it: it is about to, or it died first.
    A second copy is queued in case it died.
    """
    queue = extraction_queue()
    base = rq_id = f"extraction-{job_id}-r{revision}"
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
        run_extraction_job,
        str(job_id),
        job_id=rq_id,
        job_timeout=int(os.getenv("EXTRACTION_JOB_TIMEOUT", "3600")),
        result_ttl=24 * 3600,
        failure_ttl=7 * 24 * 3600,
    )
    return rq_id
