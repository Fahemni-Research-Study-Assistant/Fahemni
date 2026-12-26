"""HTTP metrics and structured request logging for Fahemni."""

import json
import logging
import time
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from starlette.middleware.base import BaseHTTPMiddleware


REGISTRY = CollectorRegistry()

HTTP_REQUESTS = Counter(
    "fahemni_http_requests_total",
    "Total HTTP requests processed by Fahemni",
    ["method", "route", "status"],
    registry=REGISTRY,
)

HTTP_DURATION = Histogram(
    "fahemni_http_request_duration_seconds",
    "HTTP request processing duration in seconds",
    ["method", "route"],
    registry=REGISTRY,
)

logger = logging.getLogger("fahemni.http")

EXCLUDED_PATHS = {
    "/metrics",
    "/health",
    "/ready",
}


class MonitoringMiddleware(BaseHTTPMiddleware):
    """Collect bounded HTTP metrics and sanitized request logs."""

    async def dispatch(self, request: Request, call_next):
        if request.url.path in EXCLUDED_PATHS:
            return await call_next(request)

        request_id = str(uuid4())
        started = time.perf_counter()
        status = 500

        request.state.request_id = request_id

        try:
            response = await call_next(request)

            status = response.status_code
            response.headers["X-Request-ID"] = request_id

            return response

        finally:
            duration = time.perf_counter() - started

            matched_route = request.scope.get("route")

            route = getattr(
                matched_route,
                "path",
                "unmatched",
            )

            method = request.method

            if method not in {
                "GET", "POST", "PUT", "PATCH",
                "DELETE", "HEAD", "OPTIONS",
            }:
                method = "OTHER"

            HTTP_REQUESTS.labels(
                method=method,
                route=route,
                status=str(status),
            ).inc()

            HTTP_DURATION.labels(
                method=method,
                route=route,
            ).observe(duration)

            event = {
                "timestamp": datetime.now(UTC).isoformat(),
                "level": "ERROR" if status >= 500 else "INFO",
                "service": "fahemni-api",
                "event": "http_request",
                "request_id": request_id,
                "method": method,
                "route": route,
                "status": status,
                "duration_ms": round(duration * 1000, 2),
            }

            logger.log(
                logging.ERROR if status >= 500 else logging.INFO,
                json.dumps(event),
            )


def metrics_response() -> Response:
    """Expose metrics using the Prometheus exposition format."""

    return Response(
        content=generate_latest(REGISTRY),
        headers={"Content-Type": CONTENT_TYPE_LATEST},
    )


def configure_request_logging() -> None:
    """Configure JSON request logs without duplicate handlers."""

    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)