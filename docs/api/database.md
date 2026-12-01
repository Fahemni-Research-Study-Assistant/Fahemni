# Week 1 database

## Tables and scope

- `papers`: paper ID, filename, optional title, page count and creation time.
- `passages`: extracted text linked to its paper, page and source reference.
- `jobs`: background-task identity, type, status and timestamps.
- `notes`: notes linked to a paper and optionally a passage from that same paper.

The extractor's paper UUID is preserved when saving. Source references use
`<paper_id>:p<page_number>`. Each extracted page is initially one passage.
Section labels and text offsets remain empty until accurate values are supplied.
The API stores metadata and extracted text; original PDF file retention is separate.
Full job and note APIs are outside this Week 1 database follow-up.

## Start and migrate

Run from the repository root in PowerShell, with Docker Desktop running and the
existing local `.env` configured. Keep the same repository folder and Compose
project name across restarts so the same named database volume is reused.

```powershell
docker compose config --quiet
docker compose up --build -d --wait api
docker compose exec -T api alembic upgrade head
docker compose exec -T api alembic current
```

Apply migrations after pulling changes that add migrations. No new migration is
needed for this follow-up: the existing schema already defines the constraints.

## API

- `POST /papers`: validate a PDF, extract text and commit its metadata/passages.
- `GET /papers/{paper_id}`: retrieve saved metadata and ordered passages.

## Automated database checks

The API image excludes tests. Bind-mount the local API directory to run the actual
working-tree tests against the running PostgreSQL service:

```powershell
$RepoRoot = (Get-Location).Path
$ApiDir = Join-Path $RepoRoot "services\api"
docker compose run --rm --no-deps -T -v "${ApiDir}:/app" api python -m pytest tests/test_database_models.py -v
docker compose run --rm --no-deps -T -v "${ApiDir}:/app" api python -m pytest tests -v
```

`test_database_models.py` adds 11 cases:

- Job save/reload for the default `queued` status and `started`, `finished`, `failed`.
- Database rejection of four invalid statuses through `ck_jobs_status_valid`.
- Note save/reload with its passage and source paper.
- A paper-level note with no passage.
- Database rejection of a passage from another paper through
  `fk_notes_passage_same_paper`.

Successful round-trip tests remove ORM objects before reloading, so assertions
inspect database results. Constraint tests check PostgreSQL error codes and the
specific violated constraint. The shared fixture rolls each test back.

These transaction-isolated tests do not prove durability across restarts. Use
the separate real-API check below for that evidence. The uploaded baseline has
41 backend cases; with this file it has 52. Record the actual count for your
current revision rather than assuming a fixed count after later changes.

## Restart persistence smoke check

This procedure creates a synthetic three-page PDF, uploads it through the real
running API (which commits normally), then compares the complete retrieved
record before and after recreating the containers. It uses no test fixture or
dependency override. The saved baseline stays on the host, outside the containers.

Create a fresh evidence directory and start a transcript. Run all remaining
commands in this same PowerShell window from the repository root:

```powershell
$RepoRoot = (Get-Location).Path
$ScriptsDir = Join-Path $RepoRoot "scripts"
$RunLabel = Get-Date -Format "yyyyMMdd-HHmmss"
$EvidenceDir = Join-Path $RepoRoot "logs\database-review\$RunLabel"
New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
Start-Transcript -Path (Join-Path $EvidenceDir "restart-transcript.txt")
git rev-parse HEAD
Get-FileHash services/api/tests/test_database_models.py, scripts/check_database_persistence.py -Algorithm SHA256
docker compose ps

docker compose run --rm --no-deps -T -v "${ScriptsDir}:/review-scripts:ro" -v "${EvidenceDir}:/evidence" api python /review-scripts/check_database_persistence.py seed --state /evidence/restart-proof.json
if ($LASTEXITCODE -ne 0) { throw "Seed failed. Stop and inspect the error before restarting." }

$BeforeApi = (docker compose ps -q api).Trim()
$BeforePostgres = (docker compose ps -q postgres).Trim()
Write-Output "BEFORE api_container=$BeforeApi postgres_container=$BeforePostgres"
docker compose down
if ($LASTEXITCODE -ne 0) { throw "Compose down failed." }
docker compose up -d --wait api
if ($LASTEXITCODE -ne 0) { throw "Compose startup failed. Inspect docker compose logs api postgres." }
$AfterApi = (docker compose ps -q api).Trim()
$AfterPostgres = (docker compose ps -q postgres).Trim()
Write-Output "AFTER api_container=$AfterApi postgres_container=$AfterPostgres"
if ($BeforeApi -eq $AfterApi -or $BeforePostgres -eq $AfterPostgres) { throw "Expected new API and PostgreSQL containers." }

docker compose run --rm --no-deps -T -v "${ScriptsDir}:/review-scripts:ro" -v "${EvidenceDir}:/evidence" api python /review-scripts/check_database_persistence.py verify --state /evidence/restart-proof.json
if ($LASTEXITCODE -ne 0) { throw "Persistence verification failed. Do not report a pass." }
docker compose ps
Stop-Transcript
```

Use `docker compose down` exactly as shown, without `-v` or `--volumes`: the
`postgres_data` volume holds the records being tested. This stops the current
Compose stack; `up ... api` restarts the API, PostgreSQL and Redis. To resume the
entire app afterward, run `docker compose up -d --wait`.

A successful run prints `SEED PASSED`, then `PERSISTENCE PASSED`, with the same
paper UUID and payload hash before/after. The transcript also records changed
API/PostgreSQL container IDs. The helper alone cannot prove a restart occurred;
keep its output together with the down/up transcript.

Evidence files are `restart-transcript.txt`, `restart-proof.json` (before) and
`restart-proof-after.json` (after) under the ignored `logs/database-review/`
directory. Only synthetic PDF contents are used. The helper leaves that synthetic
paper available for manual GET verification; it never deletes application data.

## CI evidence and review

The existing backend job in `.github/workflows/ci.yml` provisions PostgreSQL,
applies Alembic migrations and runs `pytest tests -v`; it automatically includes
the new model tests. Keep the other workstreams' CI jobs in place.

For review, provide the actual test output, restart transcript, before/after
paper UUID and hashes, and links to the passing checks for the latest PR commit.
Inspect the original PR #48 checks as historical evidence when available. The
uploaded commit-history PDF shows green 3/3 checks for its merged commit
`9cb6c36`; it does not contain detailed original PR job logs.

Attach or link run evidence in the PR. Do not describe this procedure, a workflow
file, or an expected test count as proof that a laptop run or GitHub run passed.
