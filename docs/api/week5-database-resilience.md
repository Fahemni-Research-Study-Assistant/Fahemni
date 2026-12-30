# Week 5 database resilience and evaluation versioning (#24)

Owner: Salma. Base snapshot: main at `6cafead` (Week 4 database PR #66).
Week 5 does not change the app API, ORM, migration files, inference, RQ workers
or frontend. It adds isolated maintenance commands, DVC versioning, tests and
a dedicated CI workflow. The current Alembic head is `b5210c200005` ([accounts](accounts.md)).

## 1. Evaluation versions

See [evaluation/README.md](../../evaluation/README.md). A reproducible,
permission-checked synthetic development catalog can be materialized and
recovered from DVC. The final evaluation data/held-out split remains dependent
on the team's approved papers and labels. Do not upload paper contents, real
notes, weights or private metrics to Git or an unapproved DVC remote.

## 2. Run the automated acceptance suite

Use a dedicated, disposable Postgres server if possible. On a Windows local
development machine with Docker Desktop running and the existing local .env
configured, from the repository root:

```powershell
py -3.12 -m venv .venv-week5
.\.venv-week5\Scripts\Activate.ps1
python -m pip install -r requirements-week5.txt
docker compose up -d --wait postgres
$cfg = docker compose config --format json | ConvertFrom-Json
$env:DATABASE_URL = $cfg.services.api.environment.DATABASE_URL -replace '@postgres:5432/', '@127.0.0.1:5432/'
$env:WEEK5_POSTGRES_CONTAINER = (docker compose ps -q postgres).Trim()
$env:WEEK5_REQUIRE_POSTGRES = '1'
python -m pytest tests/week5 -v
python -m ruff check scripts/week5_backup.py scripts/week5_dataset.py tests/week5
Remove-Item Env:DATABASE_URL, Env:WEEK5_POSTGRES_CONTAINER, Env:WEEK5_REQUIRE_POSTGRES
```

The Docker command supplies PostgreSQL client tools from the running Postgres
container; the host Python connects to the loopback port configured in Compose.
If the port is customized, adjust the host URL accordingly. Do not print
`$cfg` or `$env:DATABASE_URL`; they may contain credentials. The test creates
randomly named source/fresh/restore databases and migrates only them. It removes
only those test databases after completion. It never migrates/downgrades the
application database. The PostgreSQL role must have CREATE DATABASE rights.
No inference, network model calls or Redis are required.

Native mode for a disposable PostgreSQL server: set `DATABASE_URL` and
`PG_BIN_DIR` to that server URL and native client binary directory; then run
the same pytest command. Without either Postgres tooling variable the real
integration case skips (set `WEEK5_REQUIRE_POSTGRES=1` to fail instead).
The GitHub workflow always requires the integration check on PostgreSQL 17.

Tests cover the existing Alembic chain from the initial revision through both
merge revisions, legacy batch fields gaining NULL rather than fabricated data,
downgrade/upgrade before new-format data is created, and a fresh database at head.
They retain representative synthetic records across papers/passages/notes/jobs,
saved concepts/known flags, jargon, collections, extraction corrections/evidence,
job checkpoint JSON, audio source provenance and binary data. A real custom-format
archive is restored into a new isolated database; content fingerprints, schema
and revision are compared, restored constraints exercised, archive tampering
rejected, and an existing restore target protected. Audio data in this suite is
an arbitrary binary persistence fixture, not decoded speech.

## 3. Managed backups

Week 4's existing backup implementation remains compatible. Week 5 wraps it
to add a schema fingerprint (public columns, constraints, indexes) and applied
Alembic revision before/after backup and after restore. The underlying custom
archive is binary-safe; Week 4 row counts and ordered content fingerprints,
archive SHA-256 and Week 5 schema SHA-256 are linked by a manifest checksum.
The fingerprints provide accidental corruption/difference detection, not a
signature or a full audit of all database objects.

To verify an actual **authorized local** database, stop writers (including any
external clients), take a backup and always resume them. Run from repo root
with host Python and the Compose stack. A backup includes private content:
use an access-controlled directory outside Git or the ignored `tmp/` directory
on an encrypted local disk. Restrict filesystem permissions to the operator;
on Windows configure NTFS ACLs yourself. Do not use real data for PR evidence.

```powershell
$backupRoot = 'tmp/week5-backups'
docker compose stop api worker
try {
    python -m scripts.week5_backup backup --root $backupRoot
    if ($LASTEXITCODE -ne 0) { throw 'Backup failed; do not use incomplete folder.' }
} finally {
    docker compose start api worker
}
```

Copy the exact `WEEK 5 BACKUP PASS` directory printed by the command:

```powershell
$backup = 'tmp/week5-backups/backup-REPLACE-WITH-PRINTED-NAME'
$restoreDb = 'fahemni_w4_restore_' + (Get-Date -Format 'yyyyMMddHHmmss')
python -m scripts.week5_backup restore-check --input $backup --target $restoreDb
```

A verified backup directory contains:

| File | Purpose |
|---|---|
| `database.dump` | PostgreSQL custom-format archive (private data) |
| `manifest.json` | Week 4 archive checksum and every public table's row fingerprints |
| `week5.json` | Schema fingerprint, Alembic revision, UTC creation time, manifest checksum |
| `fahemni_w4_restore_*.json` | Original Week 4 restore receipt |
| `week5-fahemni_w4_restore_*.json` | Week 5 schema-aware restore receipt |

The tool creates a new database with the original Week 4 restore namespace,
never overwrites an existing database, never restores to the configured source,
and never switches the app connection. Restore-test databases are kept for
operator inspection; delete a known test database separately only after manual
review. Only restore trusted archives, because PostgreSQL dumps may execute SQL.
Use matching PostgreSQL client/server versions. If the backup or restore
fails, retain the incomplete folder for inspection and create a new backup or
new restore target; it will not receive a successful Week 5 receipt.

## 4. Retention policy and tests

No agreed organization retention period was supplied. The command requires a
chosen number of days, keeps at least the two newest restore-verified backups
**per source database**, and defaults to dry-run. Use a dedicated root per
database/cluster, single maintenance operator, no concurrent backup, restore or
retention. Only Week 5 managed directories with matching checksum and paired
successful receipts are eligible; corrupted, incomplete, future-dated,
unrecognized, symlinked, or additional-file directories are left untouched.

Example proposed policy (30 days; approve before physical deletion):

```powershell
python -m scripts.week5_backup retention --root tmp/week5-backups --days 30 --keep 2
# Only after reviewing the eligible list and obtaining permission:
# python -m scripts.week5_backup retention --root tmp/week5-backups --days 30 --keep 2 --apply
```

This removes only eligible managed backup directories, not live database
records, separate restore-test databases, DVC data or storage volumes. Tests
cover minimum copies, recent/old archives, dry-run vs apply, different databases,
corruption, missing receipts, unknown files, invalid policy and symlinks.
The command skips Week 4 archives; preserve or retire those manually under
the approved policy. App-data deletion/retention (user papers, notes, jobs,
audio, staged import files) is a team policy decision: retain until an approved
policy and deletion workflow exist, do not silently delete source-linked data.
Week 6 #29 owns final upgrade/rollback and app-data retention guidance.

## 5. Limits and integration

- This is PostgreSQL resilience; Redis queue state, model/voice files, external
  object storage, staged import PDFs and deployment secrets are excluded.
  Rama's #18/#23 worker recovery and Rawan's #25 staging/monitoring remain separate.
- Snapshot checks assume quiescent writers; concurrent writes or DDL cannot be
  guaranteed safe by before/after fingerprints alone. Database backups do not
  replace disaster recovery, encryption, access controls or a separate offsite copy.
- The schema fingerprint is for the current public table schema, not every object
  or ACL. Cross-major PostgreSQL restore/migration is not claimed.
- Database migrations are tested on synthetic disposable databases. Full live
  upgrade/rollback rehearsals belong to #29, final provenance verification to #34.
- Open PRs #52 (audio-source mapping), #65 (collection UI) and #68 (audio
  orchestration/concept evaluation) are outside this PR. None adds an Alembic
  revision in the supplied branch snapshots. #68 introduces its own synthetic
  concept evaluation assets; integrate them via a reviewed new catalog version
  after merge, not via a copy of the pending branch.
- Commit only source/configuration, sanitized catalog and DVC pointer. Never
  attach private dumps, receipts, URLs with credentials, generated snapshots,
  cache files or raw logs to the PR. GitHub CI and team review must still pass.

## 6. Implementation verification (24 December 2026)

The dedicated Week 5 suite passed **30/30** using Python 3.12 and an isolated
native PostgreSQL 16.2 server; the real test executed migrations, pg_dump,
pg_restore, schema/row comparison and constraint checks. Ruff passed.
DVC 3.67.1 rebuilt the pointer, restored the deleted generated snapshot from
the local cache and reported its data up to date. Snapshot SHA-256:
`ccd55635703f0830d3f319bd8a898bd125e20538d9efb1fceeda1545ebce3126`.

The repo targets PostgreSQL 17; GitHub's new workflow and the full existing
project CI have not run in the implementation environment. Confirm those
checks on the PR. The verification did not use real user data or exercise
external speech, inference, browser playback or a staging deployment.
