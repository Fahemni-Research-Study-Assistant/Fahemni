"""Redis queue configuration shared by submission and status commands."""

import os

from redis import Redis
from rq import Queue
from rq.job import Job
from rq.serializers import JSONSerializer

from .extraction_jobs import demo_extraction


def connection():
    return Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"))


def extraction_queue():
    return Queue("fahemni-extraction", connection=connection(), serializer=JSONSerializer)


def enqueue_demo(paper_id: str):
    if not paper_id.strip():
        raise ValueError("paper_id must not be blank")
    return extraction_queue().enqueue(
        demo_extraction, paper_id, result_ttl=3600, failure_ttl=3600, job_timeout=60,
    )


def job_status(job_id: str):
    job = Job.fetch(job_id, connection=connection(), serializer=JSONSerializer)
    status = job.get_status(refresh=True).value
    return {
        "job_id": job.id,
        "status": status,
        "result": job.return_value() if status == "finished" else None,
        "error": "Extraction failed; inspect local worker output." if status == "failed" else None,
    }
