"""Remember that the user asked for a job to be run (#28).

A new job is "queued" in the database as soon as its batch or audio request is created, also
if nobody ever pressed "run". If Redis then loses its queue before a worker claims the job,
only this mark tells the two cases apart, so that app.recovery can resume the first and
leave the second alone.

The mark is kept in jobs.worker_job_id, which is empty until a worker claims the job and
writes its own ID there. No migration is needed.
"""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select

from app.models import Job

SUBMITTED = "submitted"


def mark_submitted(db, job_ids: Iterable[UUID]) -> None:
    """Mark waiting jobs. Commit before talking to Redis, so an outage loses nothing.

    A locked job is skipped: a worker or another request is handling it at this moment.
    """
    jobs = db.scalars(
        select(Job)
        .where(Job.job_id.in_(list(job_ids)), Job.status == "queued", Job.worker_job_id.is_(None))
        .order_by(Job.job_id)
        .with_for_update(skip_locked=True)
    ).all()
    for job in jobs:
        job.worker_job_id = SUBMITTED
    db.flush()
