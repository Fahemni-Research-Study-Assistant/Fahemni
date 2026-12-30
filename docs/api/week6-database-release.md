# Week 6 database release rehearsal and operational runbook (#29)

Owner: Salma. Depends on Week 5 (#24) and Week 4 (#19). This is the database
workstream for the release candidate, not the team's web deployment or final
Week 7 evaluation. No application APIs, ORM models, migration scripts, queue
logic, or existing CI workflows are changed.

## 1. Acceptance and release evidence

| Issue #29 requirement | Implementation |
|---|---|
| Schema migration dry run | `scripts.week6_release`: exact Alembic head/ancestor preflight, offline upgrade/downgrade SQL for review, populated isolated upgrade, fresh-head schema parity and no-op second upgrade. |
| Backup/restore | Reuse Week 4 binary-safe archive and Week 5 schema/row checks. Restore pre-upgrade archive, back up and restore the upgraded candidate, verify an independent rollback restore. |
| Data retention | `scripts.week6_retention`: protected rollback copy, at least two newest verified copies kept, explicit age policy, read-only plan and checksum-bound opt-in apply; application-data retention policy below. |
| Upgrade/rollback guide | Sections 3–7, including writers, compatibility, deployment gate and recovery. |
| Reproducible tests | `tests/week6`, dedicated PostgreSQL 17 workflow, manual local commands below. |

Current supplied application migration chain: `89d83822a3d7` (initial) →
two branches and merge revisions → `e3140a190002` (merged Week 3) →
`f3140b190003` (requested batch fields) →
`a4190c190004` (audio records and sources; head until accounts were added; now `b5210c200005`, see [accounts](accounts.md)).
The expected head is explicit; if a subsequent merged PR adds migrations,
review the new revision chain and compatibility, update test fixtures if
needed, and rerun the rehearsal. Do not invent or stamp a revision to make
a check pass.

## 2. Reproduce on a local disposable PostgreSQL service

Requires Python 3.12, the existing `requirements-week5.txt`, PostgreSQL tools
and a server (Compose uses PostgreSQL 17). No Ollama, model weights, Redis
or frontend is required for these database tests.

On Windows PowerShell, from the repository root:

```powershell
py -3.12 -m venv .venv-week5
$py = ".\.venv-week5\Scripts\python.exe"
& $py -m pip install -r requirements-week5.txt
docker compose up -d --wait postgres
$cfg = docker compose config --format json | ConvertFrom-Json
$env:DATABASE_URL = $cfg.services.api.environment.DATABASE_URL -replace '@postgres:5432/', '@127.0.0.1:5432/'
$env:WEEK6_POSTGRES_CONTAINER = (docker compose ps -q postgres).Trim()
$env:WEEK6_REQUIRE_POSTGRES = '1'
$env:WEEK5_POSTGRES_CONTAINER = $env:WEEK6_POSTGRES_CONTAINER
$env:WEEK5_REQUIRE_POSTGRES = '1'
& $py -m pytest tests/week5 tests/week6 -v -rs
& $py -m ruff check scripts/week6_release.py scripts/week6_retention.py tests/week6
Remove-Item Env:DATABASE_URL, Env:WEEK6_POSTGRES_CONTAINER, Env:WEEK6_REQUIRE_POSTGRES, Env:WEEK5_POSTGRES_CONTAINER, Env:WEEK5_REQUIRE_POSTGRES
Remove-Variable cfg
```

Reuse an already-installed `.venv-week5` instead of reinstalling it. In a
separate Git worktree, use the original worktree's Python executable and
run Compose commands **in the original repo** with its existing .env, then
run pytest in the Week 6 worktree. If the port differs, substitute its real
loopback port. Never print the resolved Compose config or DATABASE_URL.
Do not replace credentials for an existing database volume or delete volumes.

The fixture creates its own randomized synthetic source and restore databases,
and cleans up only its generated aliases. The existing app database is not
migrated, downgraded, dropped or seeded. The role needs database creation and
read access to `pg_control_system()` (the local Compose test role has it).
On a disposable native PostgreSQL instance, set `DATABASE_URL` and
`PG_BIN_DIR` instead of the container variable. Integration tests skip when
no tools are configured unless `WEEK6_REQUIRE_POSTGRES=1` (CI always sets it).
Windows permissions may prevent the symlink tests; pytest reports this explicitly.

Tests contain a populated previous schema with existing notes, passages,
collection/batch/checkpoint records; a populated current head with binary
audio and non-null requested fields; and two deliberately failed upgrades
(one raises an error, one silently mutates records). Both failure cases
must block the candidate while recovering the original baseline. Week 5
regression tests additionally exercise all saved study/extraction records,
DVC manifest rules and the complete migration chain. The data are synthetic.

## 3. Pre-release checklist and trusted backup

Actual staging release is coordinated with Rawan (#30). Before any real upgrade:

1. Agree on an exact candidate Git commit/tag, immutable image identifiers,
   previous known-good app/worker images, current database revision, PostgreSQL
   major version, target revision and staging service configuration. Record them
   in the release evidence, without secrets; inspect `alembic heads` and
   `alembic current` on the correct environment. Never point staging at production.
2. Confirm free disk for the original backup, baseline restore copies, candidate
   database, candidate dump/restore and rollback copy; allow extra space for WAL.
   Use an isolated, access-controlled PostgreSQL service of the same major
   version. Do not use a public or production service for rehearsals.
3. Arrange a maintenance window. Pause frontend writes, API/worker writers and
   external clients; drain or coordinate interrupted jobs with Rama. Preserve
   Redis state, staged import files, original Compose volumes and deployment
   config separately (PostgreSQL backup does not include them). Do not clear
   queues or use `docker compose down -v`.
4. Take a fresh consistent Week 5 managed backup of the exact pre-upgrade
   database. Keep at least one additional verified copy on approved separate
   protected storage. Restore-verify before approving the release. A checksum
   alone is not a backup test. Do not use untrusted PostgreSQL dumps.
5. Store private backup and rehearsal output outside Git on an encrypted,
   access-controlled drive; Unix output directories are created with restricted
   permissions, but Windows ACLs and inherited permissions need operator
   configuration. The new commands allow output inside the repo only below
   its ignored `tmp/` path. Never commit dumps, private row fingerprints, receipt
   files, actual retention plans, database URLs, logs or user content.

For an **authorized, isolated staging environment**, set the host Python
`DATABASE_URL` from private configuration, using the direct
`postgresql+psycopg://...@host:port/db` TCP URL with no query parameters.
For Compose set `$container` to its explicit PostgreSQL container ID and
`$sourceDb` and `$role` to the exact source database and role. Use the server
and client tools on that same service; the rehearsal compares the server
system identifier, role and major version using the native/host connections.
This direct-connection tool does not configure remote TLS, tunnels or pooled
connections; use an approved private staging network or local service.
The role must be able to create test databases and query cluster identity.

Example maintenance sequence (variables are private/operator-provided; not
required for the synthetic tests above):

```powershell
# Run in the authorized staging Compose project, not a production environment.
# Set $privateRoot to an existing access-controlled directory outside Git.
$backupRoot = Join-Path $privateRoot "managed"
docker compose stop frontend api worker
& $py -m scripts.week5_backup --container $container --database $sourceDb --user $role backup --root $backupRoot
if ($LASTEXITCODE -ne 0) { throw "Backup failed; hold release." }
# Set $backup to the exact printed backup directory, not the entire root.
$verifyDb = "fahemni_w4_restore_" + [guid]::NewGuid().ToString("N").Substring(0,12)
& $py -m scripts.week5_backup --container $container --database $sourceDb --user $role restore-check --input $backup --target $verifyDb
if ($LASTEXITCODE -ne 0) { throw "Restore check failed; hold release." }
```

The previous release should remain in maintenance until cutover or an explicit
decision to resume the unchanged known-good deployment. If taking a backup
only for rehearsal, restart the original unchanged stack after the consistent
backup is created. Do not keep a real deployment offline unnecessarily;
coordinate with its owner. No automatic app stop/start is performed by these
scripts. For native tooling use `--native --bin-dir <bin>` and the same source
URL. Do not run this example on an active application without permission.

## 4. Schema migration dry run and release-candidate recovery

Use the source-controlled candidate checkout and trusted pre-upgrade archive.
Use a new output directory outside the managed backup root; it must not exist.
The command cannot migrate the configured source database. Native or explicit
container mode is required; it refuses a mismatched PostgreSQL cluster/role
or major version. This operation creates disposable databases on the selected
server, so provision accordingly.

```powershell
$head = "b5210c200005"  # Confirm against the actual candidate's Alembic head.
$runDir = Join-Path $privateRoot ("rehearsal-" + [guid]::NewGuid().ToString("N"))
& $py -m scripts.week6_release --container $container --backup $backup --output $runDir --expected-head $head
if ($LASTEXITCODE -ne 0) { throw "Rehearsal blocked; inspect private rehearsal.json." }
```

Native alternative: replace `--container $container` with
`--native --bin-dir $pgBin` and provide the host DATABASE_URL for that server.

What it verifies:

1. Archive and linked metadata hashes, known source revision, exact single
   candidate head and ancestor relationship. The report includes a deterministic
   migration source-bundle SHA-256 (normalized LF), not a full application hash.
2. Copy the baseline archive/metadata into the private output; leave the
   original backup and receipt files unchanged. Restore the copy into a new
   `fahemni_w4_restore_*` database.
3. Render `upgrade-review.sql` and
   `downgrade-review-DO-NOT-EXECUTE.sql` offline. If already at head, record no
   revision change. Review SQL for unexpected drops, type changes, lock duration,
   defaults or constraints. Neither SQL file is executed by the script.
4. Run the candidate's actual online Alembic upgrade **only on the restored
   clone**. Compare all pre-existing public application tables/columns, row
   counts and ordered row-content fingerprints (excluding Alembic's revision
   table). New columns/tables may appear; existing columns or tables disappearing
   or old values changing block release. A future intentionally transforming
   migration needs explicit, migration-specific acceptance checks rather than
   disabling this guard.
5. Compare the upgraded schema fingerprint/revision to a separate fresh database
   migrated from base to the exact same candidate head. Reapply upgrade and
   confirm rows and schema do not change.
6. Take a Week 5 managed backup of the upgraded clone, restore to another
   isolated alias, and verify full rows, schema, constraints/indexes and revision.
7. Restore the original baseline into a new independent rollback alias and
   verify that its full row/schema/revision state matches the original.
   Attempt this even if upgrade, schema parity or candidate backup fails.

`rehearsal.json` contains status, step outcomes, source/candidate revisions,
migration bundle hash, PostgreSQL major, number of preserved application
tables, rollback status and generated scratch database aliases. It has no
connection credentials, table row fingerprints or paper contents. Keep it
locally; share only the sanitized checklist/aggregate status, not raw backup
files or receipt metadata. A failure is nonzero exit, never a success even
when rollback succeeds. A preflight failure before output creation has no
report. Inspect the failed step locally; rerun only in a new output directory
after correcting the cause. Raw subprocess logs are suppressed to avoid
disclosing private data. The source archive is never overwritten.

Scratch DBs are deliberately retained by the **operator** command for
inspection; automated tests clean theirs. Once no longer needed, review each
exact generated alias in the report with the database owner. Drop only those
confirmed disposable aliases using an explicit command against the same test
server, e.g. `docker exec <container> dropdb -U <role> --maintenance-db=postgres <exact-scratch-alias>`.
No wildcards, no app database name, no --force, no volume removal. Keep required
rollback targets until the release is accepted.

## 5. Data retention policy and reviewed backup plan

There is **no team-approved retention duration or application-data deletion
policy** in the supplied plan. Proposed release policy (not an automatic purge):

| Data | Recommended handling until policy approval |
|---|---|
| Approved PostgreSQL backups | Review 30-day example; keep at least two newest restore-verified backups in each dedicated root **and** explicitly protected known-good release/rollback copies. Keep additional off-host protected copy. |
| Source PDFs, passages, identifier/source provenance | Retain while referenced by saved notes, extraction evidence, concept records or audio; delete only through an authorized dependency-aware process. |
| Notes, jargon, saved concepts, correction history | Retain to preserve the user's work and audit trail; no bulk time-based deletion in this release. |
| Collection/batch/job and retry records | Retain active/retryable and referenced records. Define archived-job policy with Rama; do not clear Redis or remove live job rows here. |
| Transcripts and audio BYTEA | Retain linked source provenance with the output; agree on deletion and size policy before removing any content. |
| Staged/import files, Redis, infrastructure logs, model files | Separate owners and storage lifecycles; not covered by PostgreSQL backup or this deletion command. Coordinate with Wesal, Rama and Rawan. |
| DVC allowed evaluation manifests | Preserve published version pointers and permitted evidence; do not erase or redistribute private papers. Final artifact packaging is Week 7 #34. |

Deletion of real user data requires agreed scope, access policy, dependency
handling, deletion verification, and backup lifecycle decisions. A deleted
record can remain in older protected backups until approved expiration.
Do not claim a live-data deletion workflow or scheduled policy was implemented.
Do not use Week 5 standalone `retention --apply` on a release backup root that
needs protected rollback copies: it does not support release pins.

Week 6 adds a reviewed plan using Week 5 checksum/paired-receipt validation.
Use a dedicated root per source database and cluster, with a single maintenance
operator and no simultaneous backup, restore, or retention. Unmanaged,
unverified, corrupt, incomplete, future-dated, link/junction, orphan receipt and
extra-file directories are not eligible. A protected rollback backup must be
valid and restore-verified. A plan must be outside its backup root and expires
after 24 hours. The inventory, exact root, cutoff, policy and protected names
are revalidated at apply time and before each deletion. Only oldest verified
archives beyond both age and minimum-keep gates can be removed. The command
never drops databases, deletes live rows or removes a DVC/Redis/import volume.

```powershell
# Set $rollbackBackupName to an exact managed backup directory name, not a path.
$reviewPlan = Join-Path $privateRoot ("retention-" + [guid]::NewGuid().ToString("N") + ".json")
& $py -m scripts.week6_retention plan --root $backupRoot --days 30 --keep 2 --protect $rollbackBackupName --output $reviewPlan
if ($LASTEXITCODE -ne 0) { throw "Retention plan failed; no deletion." }
Get-Content $reviewPlan
# Review every eligible name and record owner authorization before any apply.
# The following is an EXAMPLE, NOT part of the local acceptance tests:
# $digest = (Get-FileHash -Algorithm SHA256 $reviewPlan).Hash.ToLowerInvariant()
# & $py -m scripts.week6_retention apply --root $backupRoot --plan $reviewPlan --confirm-sha256 $digest
```

Repeat `--protect` for each release pin. The age threshold and minimum count
are explicit policy inputs, not silently imposed. If the inventory changes,
or a protected archive is corrupt, do not proceed: produce a new plan and
obtain approval. Apply is irreversible and not atomic across directories;
if interrupted or an error occurs after some approved deletions, stop,
inspect the root, and replan. An attacker with write access to backup metadata
could forge checksums; protect the storage and review provenance. This is not
a signed receipt, immutable offsite storage or an adversarial filesystem lock.

## 6. Deploy the candidate only after the rehearsal is accepted

Use Rawan's staging deployment/runbook and the exact previously reviewed code
and image builds. Database gate sequence:

- Confirm migration bundle, target revision, private baseline archive and
  independent restore evidence match the candidate. Verify all required
  GitHub workflows, including Week 5 and Week 6.
- Maintain the writer freeze and verified recovery point. Deploy the exact
  candidate images/config; run `alembic current` against the intended staging
  DB and verify its revision matches the rehearsal source. Apply `alembic upgrade
  <exact reviewed revision>` once, not a floating future target. For Compose
  with stopped API/worker, use the correct candidate API image in a one-off
  container (`docker compose run --rm --no-deps api alembic upgrade <revision>`).
  Verify `alembic current` using the same configuration. Do not stamp the DB.
- Start the exact candidate services in a restricted/staging mode. Confirm API
  health, browser, saved notes/jargon/concepts, batch/collection records,
  correction/evidence, audio record/transcript access and job behavior with
  synthetic smoke data. Check logs/metrics without private data exposure.
  Rama owns worker/job recovery and Rawan owns deployment/browser checks.
- If any gate fails, hold the release and follow rollback below. Otherwise
  record evidence and resume authorized writes; preserve known-good rollback
  archives and images until owners accept retirement. Record a candidate
  backup after deployment if authorized and restore-verify it.

The current snapshot has no newly introduced Week 6 schema revision: if
staging is already at `a4190c190004`, the live upgrade is a verified no-op. The
legacy-to-head tests still exercise actual migrations, including the new
requested-fields column and audio tables. Do not claim a staging deployment
was performed merely because this database rehearsal passed.

## 7. Restore-based rollback, not destructive downgrade

The existing downgrade from `a4190c190004` drops audio records and sources;
downgrading from `f3140b190003` drops requested batch fields. Reversing earlier
migrations removes other application tables/columns. Do not execute the
offline downgrade review SQL on a populated database. A logically destructive
migration cannot be safely reversed simply by changing its revision number.

If candidate deployment fails:

1. Stop all writers (API/worker/frontend and external clients). Preserve the
   failing candidate database and logs for diagnosis; do not overwrite or
   drop it. If writes occurred after the pre-upgrade backup, returning to that
   backup loses those new writes. Stop and obtain a reconciliation decision
   before rollback; do not silently discard data.
2. Restore the original pre-upgrade trusted archive to a **fresh** alias using
   `week5_backup restore-check` as in Section 3. Do not reuse the earlier
   verification target. Require the full row/schema/revision checks to pass.
   If the server is gone, restore using matching-major tools on replacement
   protected storage; check roles/ACLs and other non-database components
   independently. Never target the live database.
3. Restore the previous known-good candidate's images and settings from the
   recorded deployment revision. Point both API and worker at the newly
   verified rollback database using private configuration. The existing
   Compose base hardcodes the logical database name; changing only a
   PostgreSQL container's POSTGRES_DB does **not** move an existing database.
   In a staging-specific override outside Git, for example:

   ```yaml
   services:
     api:
       environment:
         DATABASE_URL: ${FAHEMNI_ROLLBACK_DATABASE_URL:?Set private verified rollback URL}
     worker:
       environment:
         DATABASE_URL: ${FAHEMNI_ROLLBACK_DATABASE_URL:?Set private verified rollback URL}
   ```

   Set that variable privately to the verified alias using the correctly
   escaped role/password and service hostname/port. Use the actual previous
   deployment's configuration and immutable images, not a fresh build of
   unreviewed main. Validate Compose with `config --quiet`, never print secrets;
   coordinate with Rawan before switching service connections. Start the
   previous stack in restricted mode and verify its `alembic current` equals
   the backup's revision. Do not automatically migrate it to the failed
   candidate head. Keep original and failed DBs untouched.
4. Verify the previous release's API/worker compatibility, health, browser
   behavior and saved records. Restore or reconcile separately backed up
   import files/queue state and model config. Resume writes only when the
   relevant owners have signed off; log release/rollback status and action
   required without leaking data.
5. Preserve original backup, previous deployment artifacts, failed candidate
   and verification evidence. No destructive in-place rollback is automated.

## 8. Scope, contracts and remaining gates

- Reuses Week 4 and Week 5 archive/receipt format version 1. Their public rows,
  schema fingerprints and revision checks remain unchanged. The Week 6
  `rehearsal.json` and retention plan format version 1 are local operational
  contracts, not application API payloads. There is no new API endpoint and
  no existing schema/API contract changed.
- Requires one candidate Alembic head and a known single-revision baseline,
  PostgreSQL same-major restore, trusted dumps and direct credentials/tools
  for the same test cluster. The copying and fingerprinting approach assumes
  quiescent writers; it does not claim a concurrent snapshot protocol.
- Public table comparison does not cover all sequences, permissions, roles,
  non-public schemas, extensions, functions, view definitions, Redis or file
  volumes. Confirm those independently if the release uses them. Cross-major
  PostgreSQL upgrades or intentional row transformations need specialized
  rehearsals. This is not a performance/large-data benchmark.
- Plan approval is an explicit operator decision, not automatic deletion of
  app data. Only synthetic data used in automated tests. Report actual tested
  counts and CI results, never invent staging evidence.
- Final data provenance and packaging, final held-out dataset, full team
  release tag/CHANGELOG, staging/browser and real deployment are separate
  workstreams (#34, #30, #35 and team). This PR should reference #29 pending
  review, CI and acceptance of its operational limits. Mark Done only once
  the team confirms the definition of done. Link sanitized evidence.
