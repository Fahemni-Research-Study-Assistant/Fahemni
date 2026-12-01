# Week 3 recovery — issue #11

Recovered from local `origin/feat/paper-imports` (725dd7c and 0f41365), adapting its metadata clients, normalizers, Redis state machine, staging service, worker, upload routes and folder UI. The original schema and unsafe full-text transport were not restored. No audio mapping changes are included.

## Setup

Use the existing PostgreSQL and Redis configuration in `.env` / Compose. Apply the forward migration before starting the updated API and worker:

```sh
docker compose up -d postgres redis
docker compose build api worker frontend
docker compose run --rm api python -m alembic upgrade head
docker compose up -d api worker frontend
```

The API and RQ worker must share `IMPORT_DIR` (default `/data/imports`). Compose mounts the same `import_data` volume into both. The worker consumes the existing `default` queue. Redis persistence remains enabled. API dependencies already include RQ, Redis, SQLAlchemy, Alembic and HTTPX; no new backend packages are needed.

Migration `b71c3e990011` follows `89d83822a3d7`. It adds nullable, uniquely indexed `doi`, `arxiv_id`, and `content_hash` columns to `papers`. Existing papers, passages, jobs and notes are preserved. It does not replace the schema or rewrite source anchors.

## API and browser flow

| Operation | Endpoint |
| --- | --- |
| Crossref metadata | `GET /papers/lookup/doi/{doi}` |
| Modern or legacy arXiv metadata | `GET /papers/lookup/arxiv/{arxiv_id}` (including slash-containing IDs) |
| Full-text accessibility | `POST /papers/fulltext/check` with `{"url":"https://..."}` |
| Acquire and persist full text | `POST /papers/import` with exactly one of `doi`, `arxiv_id`, or `url` |
| Existing direct PDF ingestion | `POST /papers` multipart `file` |
| Create folder session | `POST /papers/imports` with `{"total":N}` |
| Queue a PDF | `POST /papers/imports/{import_id}/files` multipart `file` |
| Aggregate progress | `GET /papers/imports/{import_id}` |
| Per-file status and paper ID | `GET /papers/imports/{import_id}/files` |
| Retrieve persisted passages | `GET /papers/{paper_id}` |

The homepage folder picker includes nested PDFs, excludes files larger than 25 MiB before counting the session total, and uploads files sequentially. It polls aggregate and per-file progress. Unsupported files are filtered in the browser; invalid uploads are rejected by the API or fail validation in the worker. The Next.js proxy buffer allows 26 MiB to accommodate multipart overhead; the backend still enforces **25 MiB of PDF bytes**. The existing 500-page and encrypted-PDF validation rules remain in effect.

All three ingestion paths use `paper_store.save_extracted_paper` and the existing extractor. DOI identities are URL-decoded, stripped of DOI prefixes and lowercased; arXiv versions and URL/PDF wrappers are removed for comparison. SHA-256 is computed from PDF bytes. Database uniqueness handles racing inserts. Duplicate API responses and completed folder entries carry the existing paper ID; no duplicate passages are inserted. Metadata can attach a DOI/arXiv identity to an already uploaded identical PDF. Conflicting identities are rejected rather than merging unrelated papers.

Folder states include `queued`, `processing`, `imported`, `duplicates`, `failed`, and `rejected`. Redis Lua transitions enforce job ownership and prevent double counting. Completion atomically stores the paper ID alongside progress. Workers delete successfully processed files and invalid PDFs; unexpected failures retain staged files for diagnosis.

## Full-text security

Both HEAD checks and GET downloads use the same HTTPS transport. Each hop resolves DNS, rejects any non-public address, and connects directly to the validated socket address without another hostname lookup. The connected peer must also be public. TLS still validates the original hostname using SNI and the default trust store. Environment proxies are not used. Redirect destinations undergo the same checks, with at most five redirects; credentials, non-HTTPS schemes and non-443 ports are rejected. Downloads are bounded even without Content-Length and are validated as PDFs. No publisher authentication or paywall bypass is attempted.

## Acceptance checks for issue #11

- Crossref DOI lookup returns structured metadata and maps upstream failures.
- Both modern and legacy arXiv IDs resolve; versions share one duplicate identity.
- Full-text checks and acquisition reject private destinations, including redirects; the socket connection is pinned to a validated destination.
- Direct, remote and folder imports share persistence; duplicate responses identify the stored paper.
- Unique database identities prevent concurrent duplicate rows.
- Browser folder selection queues PDFs through RQ and shows per-file status and resulting paper IDs.
- Every acquisition path retains the 25 MiB limit.
- A forward migration preserves existing paper, passage, note and job rows; ingestion, section anchoring, selection context and concept tests continue to pass.

## Verification

Run against a **dedicated test database**, with Redis available:

```sh
cd services/api
python -m alembic upgrade head
python -m alembic check
python -m pytest tests -q
```

Recovery tests cover migration of populated tables in a temporary PostgreSQL schema, concurrent DOI inserts, remote/direct identity sharing, actual RQ processing against Redis and PostgreSQL, destination pinning, private redirects and bounded downloads. The original metadata, staging, progress and upload tests were reused. CI now supplies Redis to the API test job.

Frontend checks: `npm run lint`, `npx next typegen`, `npx tsc --noEmit --incremental false`, and `npm run build -- --webpack`.

## Operational limitations

- Existing rows have no historical PDF bytes or identities to backfill. They cannot be detected by hash until an identity/hash is supplied through a matching import.
- Crossref does not always advertise an accessible PDF. Such DOI imports return an explanatory error; users can upload a PDF or supply its public HTTPS URL. Metadata and publisher availability require live upstream services.
- DOI/URL imports run within the HTTP request; folder extraction runs in RQ.
- Progress expires after 24 hours. An interrupted browser may leave unsubmitted files pending; an abrupt worker death or Redis outage can require operator reconciliation. Automatic orphan cleanup, resumable uploads and a retry UI are not included. Retained failed staging files need operator cleanup.
- Directory selection depends on browser support for `webkitdirectory`. The native picker and live publisher access still require manual acceptance checks; automated network tests use controlled metadata/HTTP responses.
- Authentication, per-user isolation and aggregate upload quotas are outside this recovery and remain necessary before exposing imports publicly.

## Local recovery test results (2026-12-01)

- Stage 1: 7 persistence/validation/extraction tests passed.
- Stage 2: 51 metadata/identity/security tests passed.
- Stage 3: 27 staging/progress/upload tests passed against local Redis.
- Final API suite: **225 passed, 1 skipped** against isolated PostgreSQL database `fahemni_week3_recovery_test` and local Redis. The skipped test requires a running Ollama model (`RUN_OLLAMA_TESTS=1`).
- Alembic upgrade and schema comparison passed: no schema drift. A populated-schema migration preservation test also passed.
- Root unit suite: **77 passed** with the MLflow and retrieval modules excluded. The complete root suite could not collect those two modules because `mlflow` and `faiss` are not installed.
- Frontend ESLint and TypeScript checks passed. The production webpack build passed after running outside sandbox subprocess restrictions, using a local copy of existing installed dependencies.
- `git diff --check` passed.

No commits, pushes or PRs were created. The original untracked `Fahemni-week3-issue-11.patch` and `chunk-1.txt` were not read or modified. Installed frontend dependencies and generated build output are ignored local artifacts.

## Changed-file inventory

- `.github/workflows/ci.yml`
- `apps/frontend/app/page.tsx`
- `apps/frontend/components/FolderImport.tsx`
- `apps/frontend/next.config.ts`
- `compose.yaml`
- `docs/week3-imports.md`
- `services/api/app/main.py`
- `services/api/app/models.py`
- `services/api/app/routers/imports.py`
- `services/api/app/routers/paper_lookup.py`
- `services/api/app/routers/papers.py`
- `services/api/app/services/arxiv.py`
- `services/api/app/services/crossref.py`
- `services/api/app/services/duplicates.py`
- `services/api/app/services/fulltext.py`
- `services/api/app/services/import_progress.py`
- `services/api/app/services/import_storage.py`
- `services/api/app/services/import_worker.py`
- `services/api/app/services/paper_store.py`
- `services/api/app/services/redis_client.py`
- `services/api/migrations/versions/b71c3e990011_paper_import_identity.py`
- `services/api/tests/recovery/test_concurrent_identity.py`
- `services/api/tests/recovery/test_fulltext.py`
- `services/api/tests/recovery/test_migration.py`
- `services/api/tests/recovery/test_persistence.py`
- `services/api/tests/recovery/test_remote_api.py`
- `services/api/tests/recovery/test_worker_integration.py`
- `services/api/tests/test_arxiv.py`
- `services/api/tests/test_crossref.py`
- `services/api/tests/test_duplicates.py`
- `services/api/tests/test_import_progress.py`
- `services/api/tests/test_import_storage.py`
- `services/api/tests/test_import_upload_api.py`

## Targeted final correction pass (2026-12-01)

- Public destination validation now explicitly excludes multicast, reserved,
  unspecified, loopback, link-local and private addresses, in addition to requiring
  `is_global`. IPv4-mapped IPv6 destinations are checked as IPv4. The same policy
  applies to DNS results and connected peers. Pinning, redirect validation,
  HTTPS/443 restrictions and TLS hostname verification remain intact.
- A 30-second overall deadline covers each HEAD check or PDF acquisition across
  redirects. A socket watchdog interrupts stalled or trickling HTTP/TLS traffic;
  the async deadline also bounds waiting for DNS resolution. An OS resolver call
  already running in a thread cannot be forcibly cancelled, but its result is
  checked against the deadline before any connection is opened.
- Both remote endpoints return controlled 502 errors for `HTTPException`
  (including malformed status lines and incomplete reads) and timeouts.
  Invalid Content-Length values and bodies shorter than their declared length
  are rejected. Existing PDF validation and byte limits remain in place.
- Folder polling uses one timeout scheduled after both requests settle. It stops
  only after aggregate completion and a successfully retrieved, complete set of
  terminal per-file results. Failed detail requests retry. Unmount clears the
  timeout, aborts requests and prevents subsequent state updates/scheduling.

### Actual final verification

- Targeted API security, remote acquisition, persistence, migration, metadata,
  identity, staging, progress, upload and real RQ folder tests: **125 passed**.
- Full API suite: **263 passed, 1 skipped** against the dedicated
  `fahemni_week3_recovery_test` PostgreSQL database and local Redis. The skip is
  the opt-in live Ollama test. Alembic upgrade and schema comparison passed.
- Component polling regression harness: **3 passed**, using
  `node apps/frontend/tests/folder-polling.test.mjs`. It exercises the actual
  effect with controlled React hooks, fetch responses and timers: final results,
  non-overlap, retry after detail failure, terminal states and unmount cleanup.
- ESLint, Next.js type generation and TypeScript checks passed.
- Production webpack build (`npm run build -- --webpack`) passed. The configured
  default `npm run build` was attempted: sandbox font downloads failed first;
  retry with network access reached a Turbopack subprocess port-binding error
  (`Operation not permitted`). Default Turbopack build remains locally blocked;
  this is not recorded as a successful reproduction of CI's build command.
- Root `python -m pytest tests/unit -q` still fails collection in two modules:
  missing local `mlflow` and `faiss`. Both CI jobs that run that suite (`ml` and
  `extraction`) install `requirements-dev.txt`, which explicitly pins
  `mlflow==3.18.0` and `faiss-cpu==1.16.0`. The API job installs its separate
  requirements and runs only `services/api/tests`, which passed locally.
  Therefore these local missing packages are not omissions from the configured
  CI installation. A clean CI install/run was not performed; no dependency
  versions or workflow settings were changed in this pass.
- `git diff HEAD --check` passed after removing pre-existing trailing whitespace
  and excess EOF blank lines in the recovered changes.

Behavioral changes in this pass are limited to `fulltext.py`,
`routers/paper_lookup.py`, and `FolderImport.tsx`, with regressions in
`recovery/test_fulltext.py`, `recovery/test_remote_api.py`, and the new
`apps/frontend/tests/folder-polling.test.mjs`. This document records the results.
Whitespace-only cleanup affects services `arxiv.py`, `crossref.py`,
`duplicates.py`, `import_progress.py`, `import_storage.py`, `redis_client.py`,
and tests `test_crossref.py`, `test_duplicates.py`, `test_import_storage.py`.
No commits, pushes, PRs, audio-branch changes or changes to PR #52 were made.
