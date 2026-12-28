"""Tests for HTTP metrics and structured request logging."""

import json
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from app.main import app
from app.monitoring import logger


client = TestClient(app)


def test_metrics_endpoint():
    response = client.get("/metrics")

    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    assert "fahemni_http_requests_total" in response.text
    assert "fahemni_http_request_duration_seconds" in response.text


def test_http_request_metrics():
    response = client.get("/monitoring-test-probe")

    assert response.status_code == 404

    metrics = client.get("/metrics").text

    assert (
        'fahemni_http_requests_total'
        '{method="GET",route="unmatched",status="404"}'
        in metrics
    )


def test_request_correlation_id():
    first = client.get("/monitoring-test-probe")
    second = client.get("/monitoring-test-probe")

    first_id = first.headers["X-Request-ID"]
    second_id = second.headers["X-Request-ID"]

    UUID(first_id)
    UUID(second_id)

    assert first_id != second_id


def test_structured_request_log():
    with patch.object(logger, "log") as log:
        response = client.get("/monitoring-test-probe")

    assert response.status_code == 404
    log.assert_called_once()

    event = json.loads(log.call_args.args[1])

    assert event["service"] == "fahemni-api"
    assert event["event"] == "http_request"
    assert event["method"] == "GET"
    assert event["route"] == "unmatched"
    assert event["status"] == 404
    assert event["duration_ms"] >= 0
    assert event["request_id"] == response.headers["X-Request-ID"]


def test_sensitive_request_data_is_not_logged():
    secret = "synthetic-sensitive-test-value"

    with patch.object(logger, "log") as log:
        client.post(
            f"/monitoring-test-probe?token={secret}",
            json={"private_text": secret},
            headers={"Authorization": f"Bearer {secret}"},
        )

    log.assert_called_once()

    message = log.call_args.args[1]

    assert secret not in message


def test_monitoring_endpoints_excluded():
    with patch.object(logger, "log") as log:
        client.get("/health")
        client.get("/metrics")

    log.assert_not_called()
