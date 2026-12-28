# Week 5 - Monitoring, CI and Web Deployment

## Overview

- **Issue:** #25
- **Owner:** Rawan
- **Workstream:** Infrastructure and MLOps
- **Branch:** `feat/issue-25-monitoring-ci-infrastructure`

This workstream introduces application observability, structured HTTP logging, dependency readiness checks, CI improvements, and an optional web deployment configuration.

## 1. Implementation

### Prometheus

The FastAPI application exposes HTTP metrics through `/metrics` using `prometheus-client`.

Collected metrics:

| Metric | Type | Labels |
|---|---|---|
| `fahemni_http_requests_total` | Counter | method, route, status |
| `fahemni_http_request_duration_seconds` | Histogram | method, route |

Route templates are used to limit metric cardinality. Unrecognized routes are grouped under `unmatched`.

Health, readiness and metrics endpoints are excluded from HTTP request instrumentation.

Prometheus uses a 15-second scrape interval and seven-day metrics retention.

### Grafana

Grafana automatically provisions the Prometheus data source and the Fahemni API Overview dashboard.

Dashboard panels:

- API scrape availability.
- Requests per second.
- Server error rate.
- HTTP requests by status.
- P95 request latency.
- Request rate by endpoint.

Monitoring services are optional and use persistent Docker volumes.

### Structured logging

HTTP request events are emitted as JSON with the following fields:

- timestamp
- level
- service
- event
- request_id
- method
- route
- status
- duration_ms

Each instrumented HTTP request receives a generated correlation identifier, returned through the `X-Request-ID` response header on normal responses.

The monitoring middleware does not log request bodies, authorization headers, query parameters or raw PDF contents.

### Service health checks

Docker health checks cover the frontend, API, PostgreSQL, Redis and RQ worker.

The worker health check verifies Redis connectivity and active worker registration.

## 2. API contracts

### GET /health

Returns HTTP 200 when the API process is responsive.

```json
{
  "status": "ok",
  "service": "fahemni-api"
}
```

### GET /ready

Returns HTTP 200 when PostgreSQL and Redis connectivity checks succeed.
PostgreSQL readiness verifies connectivity using a `SELECT 1` query.
It does not verify database schema readiness, migration completion or
the existence of application tables. Alembic migrations must be applied
separately before using database-dependent application features.
```json
{
  "status": "ready",
  "service": "fahemni-api",
  "checks": {
    "postgres": true,
    "redis": true
  }
}
```

Returns HTTP 503 with `status: not_ready` when a required dependency is unavailable.

### GET /metrics

Returns Prometheus-compatible text exposition data containing HTTP request counters and duration histograms.

## 3. Configuration

Required environment variables are documented in `.env.example`.

| Variable | Purpose |
|---|---|
| `POSTGRES_PASSWORD` | PostgreSQL authentication |
| `GRAFANA_ADMIN_USER` | Grafana administrator username |
| `GRAFANA_ADMIN_PASSWORD` | Grafana administrator password |
| `OLLAMA_URL` | Optional inference service endpoint |

Grafana credentials are required only when enabling the monitoring configuration.

Use strong, unique deployment credentials. Actual `.env` files must not be committed.

## 4. Local deployment

Docker Compose 2.24.4 or later is required for the deployment override syntax.

Prepare a local `.env` using `.env.example` and replace all credential placeholders.

Start the standard application:

```bash
docker compose up -d --build --wait
docker compose exec -T api alembic upgrade head
```

Start the application with monitoring:

```bash
docker compose -f compose.yaml -f compose.monitoring.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.monitoring.yaml exec -T api alembic upgrade head
```

Local service addresses:

- Frontend: http://localhost:3000
- API: http://localhost:8000
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3001

The provisioned dashboard is available at:

http://localhost:3001/d/fahemni-api-overview

## 5. Restricted web deployment

Start the deployment configuration:

```bash
docker compose -f compose.yaml -f compose.monitoring.yaml -f compose.deployment.yaml up -d --build --wait
```

Apply database migrations when deploying a new database or schema version:

```bash
docker compose exec -T api alembic upgrade head
```

The deployment override removes published host ports for FastAPI, PostgreSQL and Redis.

Frontend, Prometheus and Grafana are bound to localhost. Frontend-to-backend communication continues through the internal Docker network and Next.js proxy.

This configuration provides a foundation for deployment behind a reverse proxy. Public HTTPS and application authentication must be configured before exposing the application externally.

## 6. GitHub Actions CI

The existing CI workflow is extended with:

- Frontend automated test execution.
- API readiness verification.
- Prometheus metrics endpoint verification.
- Monitoring Docker Compose configuration validation.
- Prometheus configuration validation using promtool.

Existing backend, frontend, extraction and database workflows are preserved.

## 7. Automated verification

Run the following commands from the repository root in PowerShell:

```powershell
$tests = (Resolve-Path .\services\api\tests).Path

docker compose run --rm --no-deps `
    -v "${tests}:/app/tests" `
    -w /app `
    -e PYTHONPATH=/app `
    api python -m pytest `
    tests/test_health.py `
    tests/test_readiness.py `
    tests/test_monitoring.py -q
```

Use a dedicated test environment when running broader database integration suites.

Observed result:

```text
11 passed in 2.21s
```

Coverage includes:

- Existing health endpoint compatibility.
- Successful dependency readiness.
- PostgreSQL failure reporting.
- Redis failure reporting.
- Liveness during dependency failures.
- Prometheus metrics exposition.
- HTTP request counting.
- Request correlation identifiers.
- Structured JSON logging.
- Sensitive request data exclusion.
- Monitoring endpoint exclusion.

## 8. Runtime verification

Verification performed on December 26, 2026, using Docker Compose v2.39.4-desktop.1.

| Verification | Observed result |
|---|---|
| Standard Compose configuration | Passed |
| Monitoring Compose configuration | Passed |
| Deployment Compose configuration | Passed |
| Prometheus configuration syntax | Passed |
| Docker service startup | Seven running services |
| API liveness | HTTP 200 |
| API readiness | PostgreSQL and Redis ready |
| Prometheus API scrape | UP |
| Grafana dashboard provisioning | Six panels displayed |
| Grafana server error rate | 0% during observed test |
| HTTP status metrics | 200, 404 and 405 observed |
| Structured request logs | Valid JSON request events |
| Automated tests | 11 passed |
| Frontend through deployment configuration | HTTP 200 |
| Frontend proxy health and readiness | Passed |
| Direct API host port 8000 | Connection rejected |
| PostgreSQL and Redis host ports | Not published in deployment configuration |
| Local environment file | Ignored by Git |

### Reproduce monitoring behavior

With the standard monitoring configuration running:

```powershell
1..20 | ForEach-Object {
    curl.exe -s -o NUL http://localhost:8000/openapi.json
    curl.exe -s -o NUL http://localhost:8000/monitoring-test-probe
    Start-Sleep -Milliseconds 500
}
```

Inspect metrics:

```powershell
curl.exe -fsS http://localhost:8000/metrics
```

Inspect structured logs:

```powershell
docker compose logs --tail=100 api |
    Select-String '"event": "http_request"' |
    Select-Object -Last 3
```

Verify Prometheus configuration:

```bash
docker compose -f compose.yaml -f compose.monitoring.yaml exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
```

Open the Grafana dashboard and verify availability, request rates, response status distribution and latency.

For restricted deployment verification:

```powershell
curl.exe -fsS http://localhost:3000/backend/health
curl.exe -fsS http://localhost:3000/backend/ready
Test-NetConnection localhost -Port 8000 -InformationLevel Quiet
```

The final command should return False.

## 9. Secrets and data protection

- Actual environment files are excluded from Git.
- Credentials must be supplied externally.
- CI uses disposable test credentials.
- Monitoring ports are restricted to localhost.
- Database and API host ports are removed in restricted deployment mode.
- Private PDFs, model weights, database exports and real credentials must not be committed.

Docker environment variables are accessible to authorized Docker administrators. Production secret management requires deployment-specific configuration.

## 10. Known limitations

- HTTP metrics are process-local and intended for the current single-process API deployment.
- Background worker execution metrics are not implemented.
- Worker health checks verify registration and state, not job completion or heartbeat freshness.
- Request duration measures middleware processing time, not full streamed-response completion.
- Some built-in routes, such as `/openapi.json`, may appear under `unmatched`.
- Structured logging covers HTTP request events; existing application and Uvicorn logs are not universally converted to sanitized JSON.
- Ollama availability is not required for core API readiness.
- PostgreSQL readiness uses the existing SQLAlchemy connection configuration.
- The deployment override restricts direct host access but is not a complete public production security boundary.
- API routes exposed through the frontend proxy still require appropriate access controls before public deployment.
- Public HTTPS, centralized log aggregation and production secret stores are outside the current implementation.
- BentoML and Kubernetes experiments are deferred because they are optional and not required for core delivery.
- The `/ready` endpoint checks database connectivity, not schema readiness or Alembic migration status.

## 11. Release notes

- Added Prometheus HTTP monitoring.
- Added an automatically provisioned Grafana dashboard.
- Added structured HTTP request logging and correlation identifiers.
- Added PostgreSQL and Redis readiness reporting.
- Extended Docker service health checks.
- Expanded GitHub Actions verification.
- Added optional monitoring and restricted deployment configurations.
- Extended environment templates and automated test coverage.

## 12. Completion status

Core implementation and local runtime verification are complete.

Final pull request review, GitHub Actions results and merge approval remain subject to the repository review process.