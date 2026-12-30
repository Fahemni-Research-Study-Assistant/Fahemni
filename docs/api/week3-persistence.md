# Week 3 collections, extraction history and job checkpoints

Issue #14, Salma. This feature adds database persistence and worker interfaces.
It uses the current Week 1 paper/passage/job records and retains Week 2 notes,
jargon and concepts. It does not replace ingestion, model inference or the queue.

## Ownership and boundaries

- Wesal imports and identifies papers. Add the resulting stored paper UUIDs to
  a collection. Redis import sessions are separate from these collection batches.
- Rama extracts custom fields and owns RQ scheduling/retry orchestration. Her
  worker claims a database job, reads its cursor, and commits progress/results
  through the interfaces below. Creating a batch creates durable pending jobs;
  it does not enqueue them automatically or run a model.
- Rawan builds the collection/comparison UI, displays progress, and sends explicit
  human corrections. Comparison/export presentation remains in that workstream.
- Rana supplies evidence retrieval/model support. The database validates source
  identities and quote presence, not scientific correctness.

Records remain paper/collection-scoped in the existing shared local application.
No user/account authorization is introduced. Review `actor` is an informational
label, not a verified identity. No Week 4 feature is included in this PR.

## Models and migration

`app/workflow_models.py` adds eight tables:

| Table | Stored information |
| --- | --- |
| collections | Name, description and identity |
| collection_papers | Membership using existing paper IDs |
| extraction_records | One extraction per collection/paper, schema/model/prompt provenance, revision |
| extraction_fields | Custom fields, status/value/reason, review state, version, original model output |
| extraction_evidence | Same-paper passage UUIDs, page and source quote |
| correction_history | Before/after state, field version, reason, actor and time |
| batch_runs | Collection batch identity, idempotent request key and requested field definitions |
| workflow_jobs | Extension of existing jobs: cursor, revision, lease, attempts and result reference |

Migration `d3140a190001` follows `c2e9a1b04f67` on uploaded main. The installer
selects `bd4c4d1ed3e9` instead if Wesal's uploaded import merge migration is already
present as the single head. It preserves all existing migration files and adds
metadata/router registration to the current files. Unknown or multiple heads
are rejected before installation; reconcile unseen schema changes rather than
forcing an installation. The new revision must be reviewed again if its parent
is changed during a later merge. Do not edit revisions already applied/shared.

The migration adds tables without replacing earlier tables. Its downgrade removes
the new results/history/jobs extensions: do not run downgrade on a working database
as a test. Migration preservation was checked on a disposable database.

## Collection and extraction API

Use port 8000 directly, or the existing browser proxy prefix `/backend`.

| Operation | Endpoint |
| --- | --- |
| Create/list collections | POST / GET `/collections` |
| Read/update/delete empty collection | GET / PUT / DELETE `/collections/{collection_id}` |
| Add existing papers idempotently | POST `/collections/{collection_id}/papers` |
| Remove an unused member | DELETE `/collections/{collection_id}/papers/{paper_id}` |
| Save/list extraction results | POST / GET `/collections/{collection_id}/extractions` |
| Read a saved extraction | GET `/extractions/{extraction_id}` |
| Correct/review one field | PUT `/extractions/{extraction_id}/fields/{field_record_id}` |
| Read correction history | GET `/extractions/{extraction_id}/fields/{field_record_id}/history` |

Collection POST/PUT: `{"name":"My collection","description":"Optional description"}`.
PUT replaces editable fields. Member POST: `{"paper_ids":["REAL_PAPER_UUID"]}`.
An unknown paper rejects the entire membership request. Repeated existing members
are harmless; duplicate IDs inside one request are rejected. Removing members
with saved extractions or job history returns 409 to retain provenance. DELETE
collection returns 409 unless it is empty and without batch history, so results and
corrections are never erased silently.

`DELETE /collections/{collection_id}?include_results=true` is the explicit choice to
erase a collection with its results, evidence, corrections, batches and extraction jobs.
Papers and other collections are kept. It returns 409 while a worker is reading one of
its papers. The web page asks for confirmation first; it cannot be undone.

Extraction input accepts Rama's 1.0 extraction shape, optionally extended with
model and prompt metadata:

```json
{
  "schema_version": "1.0",
  "paper_id": "REAL_PAPER_UUID",
  "model": "model-id",
  "prompt_version": "prompt-version",
  "fields": [
    {
      "field_id": "dataset",
      "status": "reported",
      "value": "Dataset Alpha",
      "evidence": [{
        "paper_id": "REAL_PAPER_UUID",
        "passage_id": "REAL_PASSAGE_UUID",
        "page": 1,
        "quote": "EXACT WORDS FROM THE REFERENCED PASSAGE"
      }]
    },
    {
      "field_id": "optimizer",
      "status": "not_reported",
      "reason": "The paper does not state an optimizer.",
      "evidence": []
    }
  ]
}
```

Allowed statuses: reported, not_reported, not_applicable, needs_review. Reported
fields require a value and evidence. Other statuses require a reason and no value.
Field IDs must be unique. Values are strings, matching the existing AI contract.
Datasets/models/results use named custom fields with evidence; higher-level
experiment linking remains the extractor's responsibility.

The paper must belong to the collection. Passage UUIDs must belong to that paper,
pages must match, and whitespace-normalized quotes must occur in the stored
passage. Composite database foreign keys also prevent cross-paper evidence.
Use real stored passage IDs, not source labels from an offline demonstration.

Repeating an identical extraction request returns its existing identity and the
current reviewed state. A different request for that collection/paper returns
409; it cannot overwrite corrections. There is one result set per collection/paper
in this initial version. A later model-run/versioning feature needs an explicit
design rather than silently replacing this record.

Reads include storage identities, field versions/review state/original output,
and evidence. They are richer than the strict AI extraction output contract;
do not pass a storage response wholesale to a strict AI-contract validator.

### Correction body

Send the full editable field, retaining `field_id`, together with:

```json
{
  "field_id":"dataset",
  "status":"reported",
  "value":"Dataset Alpha (reviewed)",
  "evidence":[{"paper_id":"REAL_PAPER_UUID","passage_id":"REAL_PASSAGE_UUID","page":1,"quote":"Dataset Alpha"}],
  "expected_version":1,
  "review_state":"corrected",
  "change_reason":"Clarified the dataset label",
  "actor":"Salma"
}
```

Use the returned `field_record_id` UUID in the URL. A stale version returns 409;
reload before editing again. Each accepted correction increments the field
version and extraction revision, retains the original AI value, and appends a
before/after history row in the same transaction. `accepted` can mark a reviewed
field without changing its value. History has no mutation/deletion endpoint.
The database administrator can still change records directly; this is application
audit history, not an immutable compliance log.

## Durable batch/job API

| Operation | Endpoint |
| --- | --- |
| Create an extraction batch | POST `/collections/{collection_id}/batches` |
| Read batch counts and child jobs | GET `/collections/{collection_id}/batches/{batch_id}` |
| Read durable job state | GET `/workflow-jobs/{job_id}` |
| Claim queued/expired job | POST `/workflow-jobs/{job_id}/claim` |
| Save cursor and renew lease | PUT `/workflow-jobs/{job_id}/checkpoint` |
| Atomically save extraction + finish | POST `/workflow-jobs/{job_id}/complete-extraction` |
| Record controlled failure | POST `/workflow-jobs/{job_id}/fail` |
| Retry a failed job | POST `/workflow-jobs/{job_id}/retry` |

Batch body (new batches require the durable `fields` list):

```json
{
  "request_key": "a-client-generated-unique-key",
  "paper_ids": ["REAL_PAPER_UUID"],
  "fields": [
    {"field_id": "dataset", "description": "Dataset used for evaluation"},
    {"field_id": "model", "description": "Research model evaluated in the paper"},
    {"field_id": "accuracy", "description": "Reported evaluation accuracy"}
  ]
}
```

The list must contain 1–8 unique base field IDs and nonblank descriptions
(up to 2,000 characters each). Descriptions are extraction instructions, not just
UI labels. The list is stored once in `batch_runs.fields` (PostgreSQL JSONB) and
returned as top-level `fields` by batch reads, nested child-job views, job reads
and claim/action responses. Workers must reconstruct instructions from these
responses after a restart instead of relying on process memory.

The eight-field creation limit matches the extraction worker's single-call limit:
all requested roles are extracted together so experiment IDs remain consistent.
Nine or more requested fields return 422 before a batch or its jobs are created.
This is separate from `ExtractionWrite.fields`, which still allows up to 200
output values because multiple experiments may produce values for the same role.
The database's existing 200-item storage bound and applied migrations remain
unchanged. Older batches containing more than eight definitions remain readable;
run/retry actions and the worker reject them. Create a new batch with at most
eight fields and a new request key; experiment IDs do not link across batches.

The field configuration is immutable through the API. Its IDs, descriptions and
order participate in the idempotency fingerprint: a changed configuration needs
a new request key. A replay with the original key and identical body returns
the same batch. Even description-only changes conflict rather than silently
changing instructions under an existing worker.

Use a stable key when retrying the same operation. Replaying an identical batch
returns the same child jobs; reusing its key with a different body/collection
returns 409. Progress counts are derived from PostgreSQL job rows, not supplied
by the browser or copied from expiring Redis counters. New batches can deliberately
process the same papers again, but existing saved extraction/correction data is
protected by the extraction rules above.

State names match the Week 1 jobs table: queued, started, finished, failed.
The existing `job_id` is reused, not duplicated under another application ID.
`worker_job_id` can record the actual RQ execution ID during claim.

### Legacy batches and follow-up migration

Follow-up revision `f3140b190003` adds the fields column and a JSON-array shape/
size constraint. Its installer attaches it to the current single migration head
that descends from the merged Week 3 revision. Earlier migrations are retained.

Older batches keep SQL NULL (`fields: null` in reads), because their original
instructions cannot be inferred from results or a checkpoint. Existing IDs,
statuses, cursors, saved results and review history remain unchanged/readable.
Extraction claims/retries are rejected with 409 for an unconfigured batch.
Create a new configured batch with a new request key; do not populate guessed
field definitions or reuse the old request key. Completed legacy history remains
available; an identical completed-result replay is still idempotent.

### Experiment field naming

Batch definitions contain base roles such as `dataset`, `model`, `accuracy`.
Extracted output may use those exact IDs or `exp<N>.<role>`, for example
`exp1.dataset`, `exp1.model`, `exp1.accuracy`, `exp2.dataset`, and so on. N is a
positive integer without leading zeros, local to a paper/extraction. The worker
must assign the same prefix only to fields from the same experiment/evaluation
setup. That grouping is a naming contract; it does not create an experiment table
or establish a shared identity across papers.

The `exp<digits>.` prefix is reserved for output, not user batch definitions.
Plain custom IDs, including ordinary dotted IDs, remain valid. On atomic job
completion, every output field must match an explicitly requested role, either
plain or through a valid experiment prefix. Every requested role must appear at
least once across the output; use `not_reported`/`needs_review` with a reason when
no supported value is available. This global coverage check does not require all
roles in every experiment group; mixed paper-level and experiment-level fields
remain possible. Correct experiment grouping is the worker/evaluation's job.

Unrequested/malformed/missing roles reject completion with 422 before any result
or finished status is committed. The standalone collection extraction-save API
has no batch context; it retains its existing source-validation behavior.

The output's top-level `model` metadata identifies the extraction LLM. A requested
field named `model` identifies the research model described in the source paper.
Evidence and correction history stay attached to the full stored field ID.

### Worker protocol

1. Create/read the database batch and dispatch child IDs through Rama's queue.
2. Claim a queued job using `{"lease_seconds":300,"worker_job_id":"RQ_ID"}`.
   An expired started job can be reclaimed. An active lease rejects competitors.
   The response includes the saved `fields`; use those definitions to build the prompt.
3. Retain the returned `owner_token` and `revision`; inspect `cursor` before work.
   Read-only GET does not disclose the token. Do expensive model work outside
   database transactions and renew the lease while working.
4. Save checkpoints with `{"owner_token":"TOKEN_UUID","expected_revision":1,
   "cursor":{"completed_fields":["dataset"],"next_field":"optimizer"},
   "lease_seconds":300}`. Use the new returned revision for the next write.
5. Complete with `{"owner_token":"TOKEN_UUID","expected_revision":2,
   "extraction":{...the extraction input...}}`. The result and finished status
   commit together. Replaying exactly the successful completion is idempotent.
6. For a controlled failure, send the token/current revision and `error_message`.
   The cursor remains. Retry with `{"expected_revision":CURRENT_REVISION}`,
   then claim again. New ownership invalidates the old worker's writes.

Leases are 30–3600 seconds (default 300). Checkpoints are at most 32 KiB of JSON.
Revision and ownership checks reject stale work. A two-connection race test
demonstrates only one claimant succeeds. SQL row locks and one commit protect
result/checkpoint updates; no model/HTTP/RQ work runs inside those transactions.

The cursor is opaque to storage: Rama defines its content and uses it to skip
already completed work. This feature does not itself resume a model, requeue
orphaned Redis messages, or make queue delivery exactly-once. A worker/poller
must call these interfaces; the database provides fenced ownership and durable
progress/results. Different papers can succeed/fail independently.

## Responses, bounds and errors

- Creates return 201, reads/updates/actions 200, deletion 204.
- Missing records: 404. Invalid source/body: 422. Stale version, ownership,
  idempotency-key or uniqueness conflict: 409. Database failure: safe 503.
- Lists use offset/limit, default 100 and maximum 500. Batch creation is bounded
  to 500 paper IDs and eight requested fields; extracted output to 200 fields and
  100 evidence items per field. No 3,000-paper throughput claim is made by a two-paper storage demo.
- Error messages from workers must be sanitized by their caller; do not submit
  credentials or private full document contents as error strings/cursors.
- Exact source matching proves location, not model correctness or relevance.

## Verification and publishing

`scripts/run_week3_tests.py` changes only its child test environment to a separately
created `fahemni_week3_test_*` database. It migrates/checks that database and runs
the focused and full backend tests. Imported recovery tests use Redis DB 15,
separate from this Compose application's DB 0. No flush is issued.

`scripts/check_week3_persistence.py` uses the real running API and synthetic PDFs:

1. `seed` creates a collection, a completed/reviewed extraction, a failed child
   with retained checkpoint, and an earlier-style saved note; stores a baseline.
2. Recreate API/PostgreSQL containers while preserving named volumes.
3. `verify` compares complete saved responses/identities/history/cursor and hash.
4. `resume` retries/claims the failed job, retains its cursor and completes its
   extraction. A repeated completion creates no extra result. A new resumed
   baseline is written; verify that file after recovery if desired.

The helper leaves synthetic records for inspection and does not delete user data.
Run verify before resume: recovery intentionally changes the baseline state.
It is a database/API worker-protocol demo, not a live AI or RQ pipeline demo.

Commit source, migration, tests, documentation and current OpenAPI export. Attach
your own synthetic test/restart/recovery evidence to the PR, not a database dump.
The walkthrough includes a precautionary local dump before migration; backup/
restore product features remain outside this Week 3 scope.

Issue #14 completion needs this implementation, actual tests/restart evidence,
documented worker/UI handoff, passing PR checks and review. Team-wide Week 3 also
needs real import, queue/AI processing and comparison UI integration by the other
owners. Do not close their issues from the database PR.
