# Week 4 audio persistence - Salma, issue #19

This implements audio/transcript storage, source provenance, durable job state,
and a first PostgreSQL backup/restore prototype. It uses existing `jobs` and
`workflow_jobs` lease/revision/checkpoint APIs. It does not dispatch RQ tasks,
generate scripts, synthesize speech, or change the frontend.

## Storage and migration

Run `alembic upgrade head` from `services/api`. The new single head is
`a4190c190004`, following `f3140b190003`; old migrations are retained.

- `audio_records`: original input, kind and podcast mode, generator configuration,
  input SHA-256, durable job ID, transcript/segments, audio MIME/size/SHA-256,
  actual audio bytes (`BYTEA`), and completion timestamps.
- `audio_sources`: ordered page slices, original passage IDs, exact text snapshots,
  source IDs, offsets, and original passage SHA-256. Composite foreign keys reject
  references to passages in another paper.
- Existing `jobs` and `workflow_jobs`: `job_type=audio`, status, attempts, cursor,
  ownership token, lease, revision, failure and final result.

Metadata queries defer loading the binary column. Files are bounded to 25 MiB;
this is an initial small-application design. No audio volume, new service, model,
or Python dependency is needed. A future object-store implementation would need
its own coordinated file backup and cleanup design.

## Create and reopen an audio request

`POST /papers/{paper_id}/audio-records` returns 201 and creates a queued job.

```json
{
  "request_key": "a-new-stable-id-for-this-user-action",
  "kind": "read_aloud",
  "source_kind": "selection",
  "text": "Exact source slice",
  "sources": [
    {"page_number": 1, "source_id": "PAPER_UUID:p1", "start_offset": 0, "end_offset": 18}
  ],
  "generation": {"voice": "configured-piper-voice", "settings": {"speed": 1.0}}
}
```

The example text and end offset must be replaced with values from the stored
paper. `text` equals the exact source slices joined with `\n`; no trimming,
normalization, or browser UTF-16 offset conversion is performed here. Offsets
are zero-based Python Unicode character positions and the end is exclusive.
Sources must be in page/offset order and must not overlap. Selections contain
exactly one slice. Current ingestion must supply one stored passage per page.
`source_kind` records the caller's scope label; this service validates the slices,
not section-heading detection or whether a request covers the whole paper.

Wesal's pending #52 response `{text, sources}` can be passed directly as these
two fields. This API does not call or require `/audio-source` to be merged.

For podcasts set `kind=podcast` and use one of the script modes returned by
`POST /papers/{paper_id}/podcast-script`: `two_host`, `interview`, or `lecture`.
`read_aloud` forbids `podcast_mode`. See `docs/api/podcast-generation.md` for the
request/response contract, evidence mapping, model metadata and mode definitions.
`generation` holds caller-supplied model, prompt version/hash, voice and settings
as needed (maximum 16 KiB). It is stored configuration, not independently verified
MLflow evidence. Input text and transcripts each have a 200,000 character limit.

Repeating an identical request key/payload returns the same record and job,
including under concurrent requests. Changing the input for that key gives 409;
use a new key for new work. Keys are namespaced as `audio:<request_key>` in
`workflow_jobs`, globally across papers.

`GET /audio-records/{audio_id}` reopens metadata, source snapshots, transcript and
job state. It omits binary bytes and ownership tokens. `GET
/papers/{paper_id}/audio-records?offset=0&limit=100` lists saved records (limit 1-500).

## Worker integration - Rama, issue #18

Creation only persists work. The audio orchestrator is responsible for enqueueing
and discovering waiting records after restart. It should use these existing APIs:

1. `POST /workflow-jobs/{job_id}/claim` with an optional `worker_job_id` and
   `lease_seconds` (30-3600; default 300). Retain returned `owner_token`/`revision`.
2. `PUT /workflow-jobs/{job_id}/checkpoint` with `owner_token`, `expected_revision`,
   a JSON `cursor`, and optionally `lease_seconds`. Use the returned new revision;
   renew the lease while synthesis runs. Store small progress markers, not audio
   bytes or secrets, in the cursor (existing 32 KiB limit).
3. Complete using the multipart API below. It atomically stores the output and
   marks the job finished. No model/file work should run while holding a DB lock.
4. On failure, `POST /workflow-jobs/{job_id}/fail` with the current ownership fields
   and `error_message`. Retry with `POST /workflow-jobs/{job_id}/retry` using the
   current `expected_revision`, then claim again. Cursor/source records survive.
5. A started job with an expired lease can be claimed again. Tokens/revisions fence
   out an earlier worker; expiry and a stored cursor do not automatically restart RQ.

`POST /audio-records/{audio_id}/complete` takes multipart `file` plus a JSON string
form field named `payload`:

```json
{
  "owner_token": "CLAIM_UUID",
  "expected_revision": 1,
  "transcript": "Exact source slice",
  "segments": [
    {"text": "Exact source slice", "source_positions": [0], "start_ms": 0, "end_ms": 500}
  ]
}
```

Use the latest revision, not a hardcoded 1 after checkpointing. `transcript` must
equal segment text joined with `\n`. Source positions are zero-based indices in
the record's saved source list. Each segment needs at least one valid position.
Timing is optional; when present supply both values with `end_ms > start_ms`.
Timings are caller-provided; this service does not align speech or validate timing
against decoded audio duration. Segments cannot exceed 1,000 per completion.

Read-aloud transcripts must match the stored input exactly. Podcast transcripts
may paraphrase it, but each podcast transcript segment must include one or more
`evidence` items (`source_position`, `quote`). The server checks each quote against
the immutable source snapshot at that position. A missing, unrelated or unsupported
quote rejects completion with 422. This proves quote/source integrity, not full
semantic entailment; see `docs/api/podcast-generation.md`.
Source text/identity changes after creation cause completion to return 409.

Accepted MIME values: `audio/wav` (PCM WAV integrity checked), `audio/mpeg`, and
`audio/ogg` (basic header checks). MP3/Ogg decoding and audible quality are checked
by the speech/playback owners. Uploaded filenames are ignored. Identical completed
payloads/files from the original owner are replay-safe; changed results return 409.

## Playback integration - Rawan, issue #20

After completion, `content_url` gives `GET /audio-records/{audio_id}/content`.
It serves the stored bytes with the MIME type, ETag, and `Accept-Ranges: bytes`.
A valid single byte range returns 206; invalid/multiple/unsatisfiable ranges
return 416. Output not yet complete returns 409. Route through the existing
frontend API configuration; an API-relative URL is not automatically a Next.js URL.

The persistence tests use silent synthetic WAV bytes. They do not establish that
Piper/FFmpeg, browser audio controls, or all three real podcast modes work.

## Errors and contracts

404: missing paper/record. 409: key conflict, stale ownership/revision, changed
source, immutable completed output, or DB constraint failure. 413: audio too large.
415: unsupported MIME. 422: invalid JSON/form, source range/text, transcript,
source index or file header. 503: database failure. Failed completion rolls back
both output and job state. JSON schemas are in
`packages/contracts/audio-persistence.schema.json`; FastAPI `/openapi.json`
documents paths and multipart field names.

## Backup and restore prototype

From the repository root, using host Python 3.12 and a running Compose postgres:

```powershell
$backupPath = "tmp/week4-backups/" + (Get-Date -Format "yyyyMMdd-HHmmss")
docker compose stop api worker
python scripts/week4_backup.py backup --output $backupPath
docker compose start api worker
$restoreDb = "fahemni_w4_restore_" + (Get-Date -Format "yyyyMMddHHmmss")
python scripts/week4_backup.py restore-check --input $backupPath --target $restoreDb
```

Run `docker compose start api worker` even if backup fails. The beginner guide uses
`try/finally` for this. Pause writers to keep acceptance fingerprints stable.
The script uses `pg_dump --format=custom` from the same PostgreSQL container and
streams bytes using Python subprocess file handles, avoiding Windows PowerShell
binary pipeline corruption. An existing destination directory is never reused.
It records archive SHA-256 and per-table row counts/content fingerprints before
and after the dump; detected writes cause failure, not a verified manifest.

`restore-check` validates the archive checksum, creates a NEW empty database
named `fahemni_w4_restore_<suffix>`, restores with `pg_restore --exit-on-error`,
and compares every public table against the manifest. It refuses the live database,
invalid names and existing targets. It never runs DROP/--clean on live data.
The new test database is retained for inspection, and a JSON receipt is written
beside the archive. This verifies restoration; it does not switch the application
to that database. Never downgrade the live database to test this migration.

Native CI equivalent: `python scripts/week4_backup.py --native --bin-dir PATH ...`
with `DATABASE_URL` in the environment. The CI service-container route uses
`--container ID`. Native mode supports standard TCP URLs; password is passed in
the child environment, not command arguments.

**Scope:** every public PostgreSQL table, including actual audio bytes,
transcripts, notes, papers, source text, and job checkpoints. Redis queue contents,
`import_data` files, external models/voices and deployment secrets are excluded.
This is the initial DATABASE backup required by #19, not full-site disaster
recovery, automatic scheduling, or a file-volume backup. Restored queued jobs need
the orchestrator's explicit re-enqueue/recovery policy. Backups contain user data;
keep them in ignored `tmp/`, privately outside Git and never as PR attachments.
Use trusted archives; a database dump is executable database content.
PostgreSQL references: [pg_dump](https://www.postgresql.org/docs/17/app-pgdump.html)
and [pg_restore](https://www.postgresql.org/docs/17/app-pgrestore.html).

## Reproducible acceptance

```powershell
$testDb = "fahemni_week4_test_" + (Get-Date -Format "yyyyMMddHHmmss")
docker compose exec -T postgres createdb -U fahemni $testDb
docker compose run --rm --no-deps -v "${PWD}:/workspace" -w /workspace/services/api api python /workspace/scripts/run_week4_tests.py --database-name $testDb --evidence-dir /workspace/tmp/week4-test-evidence
```

The runner uses the separate PostgreSQL test database and Redis index 15. It does
not clear Redis or remove the test database. Never run the backend suite against
the application database. Restore integration is exercised in the backend CI step with the
PostgreSQL service container. Locally, run the backup/restore commands above.
`scripts/check_week4_persistence.py` supports `seed`, `verify`, and `resume` for a
real API process restart. See the accompanying installation guide for exact steps.
