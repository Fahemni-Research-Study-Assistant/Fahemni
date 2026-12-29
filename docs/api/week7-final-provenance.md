# Final database provenance and recovery verification (issue #34)

Owner: Salma. Depends on Weeks 4–6 (#19, #24, #29). This is the database
acceptance and permitted evaluation artifact portion of the release, not
the final ML evaluation or deployment. No existing application API, schema,
migration, worker, frontend or workflow was modified.

## 1. Acceptance matrix

| Requirement | Reproducible evidence |
|---|---|
| Verify saved records | Real PostgreSQL test imports both approved PDFs via existing persistence routers; saves notes, jargon, concepts/known markers, graph, collection membership, requested fields, corrected extraction and history, job checkpoints, audio transcript and byte stream. Closes/reopens API sessions and reads the same records. |
| Verify provenance | Map original PDF SHA-256 to runtime paper UUID, exact PyMuPDF page extraction, stored source IDs and passage IDs. Check same-paper references, quotes and page coordinates, correction version chain and original model output, graph order, job/result ownership, audio source offsets/snapshot hashes and transcript segment references. |
| Verify restore/rollback | Week 5 backup/restore + Week 6 rehearsal against fully populated API-created records; compare all public-table fingerprints, schema/revision, aggregate audit and API responses on upgraded, candidate-restored and independent rollback copies. Resume an interrupted job only on the candidate copy; idempotent completion and past corrections remain intact. |
| Negative verification | Inject incorrect page, quote, history, audio source/bytes, segment position and job result into the disposable candidate; audit must fail without exposing values. Original and rollback copies stay unchanged. Week 6 regression tests also simulate failed migrations and silent row loss. |
| Package permitted evaluation artifacts | Deterministic, allowlisted ZIP with original synthetic fixtures, authorship evidence, Week 5 catalog, regenerated snapshot, DVC pointer and SHA-256 manifest. Independent verify rejects unexpected/duplicate/tampered members, invalid pointer and changed permissions. |
| Automated checks | Dedicated PostgreSQL 17 CI, isolated test requirements, no model weights. Existing Week 5 and 6 jobs remain intact. |

## 2. Local reproducibility

Python 3.12, Docker Desktop, Compose PostgreSQL 17. No GPU, model download,
Redis or frontend is required for these tests. They use the actual FastAPI
persistence routers with a dependency override for a separate database,
not the full running API, browser, Redis or ML inference. Audio is a silent
PCM test payload to check bytes, not speech quality.

Use your original repo's existing .env and Docker volumes. The following
example runs from that repo. If working in a separate Git worktree, run
Compose commands from the original repo, install into its existing
.venv-week5, and run Python tests from the Week 7 worktree using the absolute
path to the original Python executable.

```powershell
$py = ".\.venv-week5\Scripts\python.exe"
& $py --version
& $py -m pip install -r requirements-week7.txt
docker compose up -d --wait postgres
docker compose ps postgres
$cfg = docker compose config --format json | ConvertFrom-Json
$env:DATABASE_URL = $cfg.services.api.environment.DATABASE_URL -replace '@postgres:5432/', '@127.0.0.1:5432/'
$env:WEEK7_POSTGRES_CONTAINER = (docker compose ps -q postgres).Trim()
$env:WEEK6_POSTGRES_CONTAINER = $env:WEEK7_POSTGRES_CONTAINER
$env:WEEK5_POSTGRES_CONTAINER = $env:WEEK7_POSTGRES_CONTAINER
$env:WEEK7_REQUIRE_POSTGRES = '1'
$env:WEEK6_REQUIRE_POSTGRES = '1'
$env:WEEK5_REQUIRE_POSTGRES = '1'
$env:DVC_NO_ANALYTICS = 'true'
& $py -m ruff check scripts/week7_artifacts.py scripts/week7_provenance.py tests/week7
& $py -m pytest tests/week5 tests/week6 tests/week7 -v -rs
Remove-Item Env:DATABASE_URL, Env:WEEK7_POSTGRES_CONTAINER, Env:WEEK7_REQUIRE_POSTGRES, Env:WEEK6_POSTGRES_CONTAINER, Env:WEEK6_REQUIRE_POSTGRES, Env:WEEK5_POSTGRES_CONTAINER, Env:WEEK5_REQUIRE_POSTGRES, Env:DVC_NO_ANALYTICS -ErrorAction SilentlyContinue
Remove-Variable cfg -ErrorAction SilentlyContinue
```

If an existing environment is missing, create it with
`py -3.12 -m venv .venv-week5` in the original repo. Check each command
for success before continuing. The test role needs database creation and
the cluster-identity query used by Week 6. On a disposable native instance,
set explicit DATABASE_URL and PG_BIN_DIR with matching native tools.
A different host port must be reflected in the direct TCP URL.

No real application rows are inserted, migrated, modified, or dropped by the
test. The fixture reserves unique scratch DB names, migrates only its own
source, and cleans up its own generated restore aliases. All created data
are synthetic. Source and backup are preserved throughout the rehearsal.
Both failure-injection and retry run on disposable copies. Do not replace
existing database passwords or delete volumes. Do not print cfg or the
database URL; they may contain local credentials. Windows may skip the
two pre-existing Week 5/6 symlink tests; check the exact skip reason.
No PostgreSQL integration test should skip when the guard variables are set.

## 3. Provenance audit on a verified isolated restored candidate

The automated test above is sufficient for reproducing this database
workstream locally. For final staging acceptance, coordinate with Rawan and
Rama. Follow the Week 6 runbook at
[week6-database-release.md](week6-database-release.md): freeze writers, make
a trusted verified backup, restore to disposable copies, verify the upgrade,
and verify an independent original rollback. Backups and raw data stay on
approved private storage. Never cut over automatically.

After a successful rehearsal, configure DATABASE_URL privately for the exact
**candidate restore** alias, using the matching PostgreSQL credentials and
direct TCP address. The command is read-only (repeatable-read transaction
with statement timeout) and checks the exact candidate migration head.

```powershell
& $py -m scripts.week7_provenance --expected-head a4190c190004
if ($LASTEXITCODE -ne 0) { throw "Provenance verification blocked; hold release." }
```

Confirm the actual Alembic head rather than blindly using the shown revision
if future merged PRs add migrations. Audit applicable current-head copies;
an older rollback schema uses Week 5/6's exact schema and row verification
and must not be upgraded just to run the Week 7 audit.

The output reports fixed rule counts, violations, aggregate table counts,
coverage and limitations only. It does not expose row IDs, text, quotes,
audio, database connection parameters, or per-row hashes. A failed rule or
malformed/unsupported record blocks verification; consult private data and
the relevant owner rather than auto-correcting or bypassing it. It is not a
repair script and does not sign or independently certify a real release.

Use `--require-coverage` for the disposable synthetic acceptance dataset.
It requires both approved papers and populated coverage categories including
an interrupted job; an empty database cannot pass that gate. For real staging,
omitted categories are explicitly listed under unexercised_coverage. A pass
without required coverage means checked records had no detected violations,
not that every feature was exercised. Review counts and separately run missing
acceptance scenarios. Aggregate counts of real user data may still be sensitive;
publish only aggregate synthetic evidence or explicitly approved sanitized
release data. Do not paste real diagnostics into GitHub.

### Data and API contracts

- `GET /papers/{paper_id}`: stored metadata, source ID, page and passage text.
  Stable catalog source IDs (e.g. synthetic-gradient-descent:p1) are not runtime
  UUID source IDs. Match the imported PDF by its content SHA-256, then exact
  page content and runtime same-paper references; no filename matching.
- Note and jargon endpoints and saved concepts/graph use Week 2 contracts.
  Notes and additional-background jargon may intentionally be unanchored;
  paper-derived jargon, concepts and reported extraction values need evidence.
  Whitespace normalization follows the existing source validator; matching
  text is not proof of scientific accuracy.
- Collection/extraction, correction history and workflow job endpoints use
  Week 3 contracts. Reported extraction fields have evidence, and history
  connects original model output to current reviewed state with contiguous
  versions. Finished jobs must reference their own persisted result. Legacy
  batches lacking requested fields are identified as limitations, not invented.
- Audio read and content endpoints use Week 4 contracts. Page-level source
  snapshots, offsets, source positions, input/byte hashes and durable job
  ownership are checked. Transcript integrity does not establish model
  factuality or audio quality. Pending records remain pending.
- Backup/receipt contracts and schema fingerprints are those from Weeks 4–6.
  Week 7's audit verifies logical provenance in addition to byte/row integrity.

## 4. Build the permitted artifact package

From the Week 7 repository root with the same Python environment:

```powershell
New-Item -ItemType Directory -Force -Path tmp | Out-Null
$bundle = Join-Path (Get-Location) "tmp\fahemni-evaluation-v1.zip"
& $py -m scripts.week7_artifacts build --bundle "$bundle"
if ($LASTEXITCODE -ne 0) { throw "Bundle build blocked." }
& $py -m scripts.week7_artifacts verify --bundle "$bundle"
if ($LASTEXITCODE -ne 0) { throw "Bundle verification blocked." }
Get-FileHash -Algorithm SHA256 "$bundle"
```

The build refuses to overwrite an existing ZIP. For another run choose a
new path; preserve previous reviewed artifacts. No DVC remote and no model
download are needed. The script regenerates the snapshot using the pinned
PyMuPDF version, compares the reviewed v1 SHA-256 and both the DVC pointer
MD5 and size, and verifies project-original PDF hashes and permission evidence.
The byte-normalized LF text and fixed ZIP metadata make builds reproducible
across Windows/Linux. Verification does not extract anything; it compares
exact entry names/types, sizes, bytes and expected contents and checks SHA-256.

ZIP contents are limited to the two explicitly approved PDF fixtures and
their generators, v1 catalog, v1 regenerated snapshot, v1 pointer, and
release-manifest.json (8 files in total). No arbitrary directories are
scanned. No external paper PDF, private uploads, model weights, actual
user notes, recordings, database dumps, .env, local caches, raw logs,
MLflow artifacts or held-out responses are included. Do not commit the ZIP;
it is a permitted local/release artifact to publish only after team approval.
The DVC pointer and catalog remain unchanged. This bundle is not a new
license grant; it records the project-original evidence already reviewed
in Week 5. Confirm release permission with the owners before publishing.

The current approved catalog contains 2 synthetic development papers and
6 reference questions, **0 held-out papers**. The complete plan requires
10 development + 10 held-out papers and 60 questions. No final permitted
evaluation set or aggregate results from Rana, Rama or Wesal were provided
in the candidate snapshot. Never label these known synthetic papers as
unseen or derive final accuracy from their reference answers.

## 5. Team release handoff

Before closing #34, share the following sanitized evidence with Rawan
for release notes, final report and presentation. Record real values only:

| Evidence | Owner/action | Current availability |
|---|---|---|
| Candidate commit and Alembic revision | Salma + Rawan; record reviewed Git SHA and actual migrated revision | Candidate-specific; record after merge |
| Saved records + independent rollback | Salma; Week 7 test/Week 6 rehearsal results, no dumps or private values | Local/CI synthetic results; staging acceptance pending |
| Permitted evaluation v1 bundle SHA-256 and inventory | Salma; build, verify, obtain publishing approval | Reproducible synthetic baseline |
| Final permitted paper catalog and license/access decisions | Wesal + Salma; reviewed new version and DVC pointer | Not supplied, do not overwrite v1 |
| Held-out Q&A/retrieval and summary aggregates, frozen model/prompt/retrieval configuration | Rana #32 | Pending owner handoff |
| Extraction/map aggregates and 50+ attempted/successful counts | Rama #33 | Pending owner handoff |
| Final ingestion/access metrics | Wesal #31 | Pending owner handoff |
| Deployment, HTTPS, browser demo, release tag/report | Rawan #35 and team | Pending separate release acceptance |

For future approved inputs, review permissions and split isolation with
Wesal and Rana, extend the reviewed allowlist and version policy in a
separate PR, create a new catalog and DVC pointer, and independently
validate before release. Publish permitted aggregate metrics with actual
run IDs, freeze commit, denominators, dates and known limitations. Never
fabricate scores or package held-out labels before frozen evaluation. Do
not add unrestricted external content to the v1 packaging command.

## 6. Limits and release gate

The current audit targets the public tables and exact known migration chain.
It loads record metadata and text into memory and reads audio one record at a
time; it is a small-project acceptance tool, not a large-scale monitoring
service. It verifies known fixture bytes against the database, not the raw
PDF bytes of arbitrary imported documents which are not part of this
approved catalog. Source-link integrity is not a semantic grounding score.
It verifies durable database checkpoint/retry via real persistence routers,
not Redis queue throughput, model inference, server process restarts,
original PDF layout, speech synthesis, browser, external service or hosting.
Keep Week 5/6 tests and full system CI; coordinate missing tests with owners.

Do not activate retention on actual backups, perform a live downgrade, or
publish real data for this issue. The approved backup retention policy and real
release cutover remain with the agreed owners. Use Refs #34 until review,
passing CI, permitted artifact handoff and project acceptance are agreed.
The final release and held-out evidence are independent team responsibilities.

## Follow-up on the final evaluation handoff

The table in Section 5 describes the original Week 7 candidate state. The
later integrated repository contains owner-reported evaluation artifacts from
Rana, Rama and Wesal. See [Week 7 evaluation handoff](week7-evaluation-handoff.md)
for the separately versioned v2 catalog linking them and its remaining review
and staging gates. The original v1 bundle and provenance checks are unchanged.
