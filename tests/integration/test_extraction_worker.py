"""Opt-in real Redis/DemoWorker test; uses its own disposable queue."""

import uuid

from redis import Redis
from rq import Queue
from rq.serializers import JSONSerializer

from backend.src.services.demo_worker import DemoWorker
from backend.src.services.extraction_jobs import demo_extraction
from backend.src.validators.extraction import PaperExtraction


def test_worker_success_and_failure():
    import os

    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"))
    redis.ping()
    queue = Queue(f"fahemni-test-{uuid.uuid4().hex}", connection=redis, serializer=JSONSerializer)
    jobs = []
    try:
        good = queue.enqueue(demo_extraction, "synthetic-paper", result_ttl=300)
        jobs.append(good)
        bad = queue.enqueue(demo_extraction, "", failure_ttl=300)
        jobs.append(bad)
        assert good.get_status(refresh=True).value == "queued"
        assert bad.get_status(refresh=True).value == "queued"
        worker = DemoWorker([queue], connection=redis, serializer=JSONSerializer)
        worker.work(burst=True)
        assert good.get_status(refresh=True).value == "finished"
        assert bad.get_status(refresh=True).value == "failed"
        good.refresh()
        bad.refresh()
        assert good.started_at is not None
        assert bad.started_at is not None
        assert PaperExtraction.model_validate(good.return_value()).paper_id == "synthetic-paper"
        assert bad.latest_result().exc_string
    finally:
        for job in jobs:
            job.delete()
        queue.delete()



