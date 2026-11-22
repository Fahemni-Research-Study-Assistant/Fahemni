
import os

from redis import Redis
from rq import Queue


def get_redis() -> Redis:
    """Return a Redis connection using the configured URL."""
    return Redis.from_url(
        os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
        decode_responses=False,
        socket_connect_timeout=5,
        socket_timeout=5,
    )


def get_import_queue() -> Queue:
    """Return the queue used for PDF import jobs."""
    return Queue(
        "default",
        connection=get_redis(),
        default_timeout=300,
    )

