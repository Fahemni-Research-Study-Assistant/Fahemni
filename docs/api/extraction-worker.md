#  extraction worker

This proof of concept queues synthetic extraction data, validates it with Pydantic,
and returns the result. It does not read PDFs or call an AI model.

Run every command from the repository root in PowerShell.

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
docker start fahemni-redis
docker exec fahemni-redis redis-cli ping
.\.venv\Scripts\python -m scripts.extraction_demo submit demo-paper
```

Copy the returned job ID. Before starting the worker, check its queued status:

```powershell
.\.venv\Scripts\python -m scripts.extraction_demo status YOUR_JOB_ID
.\.venv\Scripts\python -m scripts.extraction_demo worker --burst
.\.venv\Scripts\python -m scripts.extraction_demo status YOUR_JOB_ID
```

Expect `finished` and the validated result. Omit `--burst` to keep the worker
listening; stop it with Ctrl+C. DemoWorker uses SimpleWorker with a timer-based timeout and executes jobs
in the worker process. Run it in a separate terminal from the application. This is a development demo; it does not isolate individual jobs in child processes. The queue and worker both use JSON serialization.

The job lifecycle is `queued -> started -> finished` or `queued -> started -> failed`.
The synthetic job is fast, so polling may miss the brief started state;
RQ's started_at timestamp records that execution began.

```powershell
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m pytest tests/integration/test_extraction_worker.py -v
.\.venv\Scripts\python -m ruff check backend/src/services scripts/extraction_demo.py tests
```

The integration test requires running Redis. It uses an isolated queue and submits
one valid job and one deliberately invalid job (blank paper ID). An exception in
the worker output is expected for that second job. It verifies finished/failed
statuses, execution timestamps, and result validation, then removes its jobs.
Default unit tests need no Redis. Integration tests are explicitly selected.

Set REDIS_URL to use a different Redis server; the default is localhost port 6379,
database 0. Do not commit credentials. Demo results and failure records expire
after one hour. Redis job states are not durable PostgreSQL application records.
Persistence, checkpoints, retries and restart recovery need coordination with Salma
and later integration; no automatic retries are implemented here. Local exception
output may include validation inputs, so use synthetic data for this demo.

If Redis has not been created yet:

```powershell
docker run -d --name fahemni-redis -p 127.0.0.1:6379:6379 redis:7-alpine
```

