"""Dependency readiness checks for Fahemni."""

import os

from redis import Redis
from sqlalchemy import text

from app.database import engine


def check_database() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def check_redis() -> bool:
    client = None

    try:
        client = Redis.from_url(
            os.getenv(
                "REDIS_URL",
                "redis://localhost:6379/0",
            ),
            socket_connect_timeout=2,
            socket_timeout=2,
        )

        return bool(client.ping())

    except Exception:
        return False

    finally:
        if client is not None:
            client.close()


def readiness_status() -> tuple[dict, int]:
    checks = {
        "postgres": check_database(),
        "redis": check_redis(),
    }

    ready = all(checks.values())

    return {
        "status": "ready" if ready else "not_ready",
        "service": "fahemni-api",
        "checks": checks,
    }, 200 if ready else 503