# Batch extraction: custom fields, progress, retry and review

Week 3, GitHub #13 (owner: Rama). A user picks papers and the fields they want
compared (for example *model*, *dataset*, *accuracy*). Fahemni extracts every field
from every paper with local Qwen, links each result to its own experiment, proves
each value with a quote from the paper, and saves it for review in the comparison
table. One failing paper never stops the others.

Storage, jobs and corrections are Salma's (#14/#57, `docs/api/week3-persistence.md`).
This workstream adds the worker that fills them and the endpoints that run it.

## Flow

```text
POST /collections/{cid}/batches              (Salma)  papers + requested fields -> one job per paper
POST /collections/{cid}/batches/{bid}/run    (Rama)   enqueue waiting jobs on RQ
RQ worker, per paper:
  claim job (reads requested fields from the database)
  small questions about at most 8 fields (extraction-v7, see extraction-cells.md):
      sort the columns -> read the results as rows -> one question per other field
      -> check each answer against its sentence -> search again if needed
  checkpoint (result saved in the cursor; lease renewed)
  complete-extraction (result + finished status in one transaction)
  on error: fail; transient errors (Ollama down, bad JSON) go straight back to queued
GET  /collections/{cid}/batches/{bid}/progress (Rama)  counts, % done, per-paper state
POST /collections/{cid}/batches/{bid}/retry-failed     re-queue failed papers only
POST /collections/{cid}/batches/{bid}/stop             cancel the papers that are not being read yet
GET  /collections/{cid}/extractions          (Salma)  results for the comparison table
PUT  /extractions/{eid}/fields/{fid}         (Salma)  accept or correct a value (history kept)
```

| File | Role |
|---|---|
| `app/extraction/cells.py` | The method in use: small questions, numbered sentences, checks |
| `app/extraction/prompt.py` | First method: prompt (`PROMPT_VERSION`), per-batch reply schema, per-item parsing |
| `app/extraction/builder.py` | First method: grounding, value check, experiment numbering, coverage of every field |
| `app/extraction/worker.py` | RQ job: claim, checkpoint, heartbeat, complete, fail, retry |
| `app/extraction/dispatch.py` | Puts jobs on the RQ queue |
| `app/routers/extraction_runs.py` | run, stop, retry-failed, progress endpoints |
| `scripts/batch_extraction_demo.py` | End-to-end demo on any PDFs (no Redis needed) |

Reused from Week 2: `app/llm/ollama.py` (model client), `app/concepts/grounding.py`
(quote matching), `app/concepts/prompt.py` (passage labels and context budget).

## Endpoints

### Start a batch
1. `POST /collections` and `POST /collections/{cid}/papers` (Salma).
2. `POST /collections/{cid}/batches` with fields (Salma):
   ```json
   {"request_key": "unique-key", "paper_ids": ["…"],
    "fields": [{"field_id": "model", "description": "The model or method that is evaluated"},
               {"field_id": "dataset", "description": "The dataset used for evaluation"},
               {"field_id": "accuracy", "description": "The reported accuracy, for that model on that dataset"}]}
   ```
   Descriptions are instructions for the model; write them like you would for a person.
3. `POST /collections/{cid}/batches/{bid}/run` → `{"enqueued": [job_id…], "rq_job_ids": […]}`.
   Enqueues queued jobs and jobs whose worker died (expired lease). Safe to call again:
   a duplicate worker is rejected by the database lease and exits as `skipped`.

### Progress — `GET /collections/{cid}/batches/{bid}/progress`
```json
{"total": 3, "counts": {"queued": 0, "started": 1, "finished": 1, "failed": 1},
 "percent_done": 67, "complete": false, "fields": [...],
 "papers": [{"job_id": "…", "paper_id": "…", "status": "started", "attempts": 1,
             "stage": null, "warnings": [], "error": null,
             "extraction_id": null}]}
```
`percent_done` counts finished and failed papers. `stage` is `"extracted"` once the
model's answer is saved in the checkpoint. `warnings` lists everything the
builder changed or dropped for that paper.

### Retry — `POST /collections/{cid}/batches/{bid}/retry-failed`
Moves failed papers back to queued and enqueues them; finished papers are never redone.

| Status | Meaning |
|---|---|
| 404 | Unknown collection/batch, or batch of another collection |
| 409 | Batch without requested fields (created before #57) |
| 422 | Batch with more than 8 fields (`run` and `retry-failed`); create a smaller batch |
| 503 | Redis unavailable; nothing is lost, call run again |

### Stop — `POST /collections/{cid}/batches/{bid}/stop`
Cancels the waiting papers: `{"batch_id": "…", "cancelled": ["paper id", …]}`. The paper being
read finishes and its answers are kept, like all earlier ones. A cancelled paper has no job any
more, so it can be removed or read again with other fields. When every paper of the batch was
cancelled, the batch is deleted too and answers 404. Safe to repeat.

## Result format

Saved through Salma's `complete-extraction` (ExtractionWrite 1.0 + `model`, `prompt_version`):

```json
{"field_id": "exp2.accuracy", "status": "reported", "value": "90.3%",
 "evidence": [{"paper_id": "…", "passage_id": "…", "page": 2,
               "quote": "TinyBERT reaches 90.3% accuracy on the Review Sentiment dataset."}]}
```

- **Experiments.** The model answers like a table: `experiments` (one row per reported
  result) and then `paper` (one value for the whole paper). Row N becomes
  `exp<N>.<field>`, so `exp2.model`, `exp2.dataset` and `exp2.accuracy` belong
  together. A field answered per experiment has its paper-level duplicate dropped.
- **Every requested field is answered** (storage requires it): if the model skips a
  field, it is saved as `needs_review` with a reason.
- **Provenance:** every result records `model` and `prompt_version`.

### Safety rules of the first method (builder)

Used only with `OllamaClient`, which the Week 6 and Week 7 scripts create.

Week 6 added quote repair, a check for mixed-up rows and a warning for left-out results:
`week6-extraction-concept-fixes.md`.

| Model output | Saved as |
|---|---|
| Quote not in the text sent to the model | dropped (warning) |
| Quote on another page than cited | kept, with the real page and passage |
| `reported` value that does not appear in its quotes (≥80 % of its words/numbers) | `needs_review` |
| `reported` without value or without a grounded quote | `needs_review` |
| Field that was not requested, malformed item | dropped (warning) |
| `not_reported` / `not_applicable` / `needs_review` without reason | default reason added |

The stored quote is always the paper's own words, so Salma's source check accepts it.

## Reliability

| Situation | Behaviour |
|---|---|
| One paper fails | Only that job is `failed`; the others continue |
| Ollama down, model missing, invalid JSON | Retried automatically: up to `EXTRACTION_MAX_ATTEMPTS` (3) with backoff 10 s, 30 s. While it waits, the paper is `queued`, not `failed`, so the batch is not reported complete too early |
| No text in the PDF, unusable reply, bad settings | Failed at once (retrying would not help); retry by hand after fixing |
| Short database outage | Retried automatically like Ollama; an answer already in the checkpoint is reused. The saved error never contains SQL or paper text |
| Unexpected error (a bug, RQ time limit) | Failed at once with the reason, so the paper does not look busy until its lease ends |
| Worker crashes mid-paper | Lease expires (5 minutes); the recovery process, or `run`, re-enqueues it; if the model had already answered, that result is reused from the checkpoint |
| Worker dies after taking a job from Redis, before claiming it | `run` queues a second copy at once, without waiting for a lease |
| Redis loses its queue | Jobs are still `queued` in PostgreSQL; the recovery process, or `run`, enqueues them again |
| A paper crashes its worker every time | Marked `failed` after 6 attempts, with a clear message; the user can still retry it |
| Paper already has a different saved result in this collection | Failed with "An extraction already exists"; the saved result is not changed |
| Model call slower than the lease | A heartbeat thread renews the lease every third of it |
| Same job enqueued twice | Second worker's claim is rejected (409) and it exits as `skipped` |

### Automatic recovery (Week 6, #28)

`python -m app.recovery` (Compose service `recovery`) looks at the database every minute
and puts interrupted jobs back on the queue, for batches and for audio. Nobody has to
press `run`. It needs a running worker: Compose restarts a crashed one by itself.

| Situation | What it does |
|---|---|
| Worker died (`started`, lease expired) | Queues the paper again |
| `queued`, `run` was pressed or the batch had begun, nothing happened for 150 s | Queues it again, for example after Redis lost its queue |
| Batch or audio request created, but `run` was never pressed | Nothing: starting it is the user's decision |
| Paper waiting for its automatic retry | Nothing |
| Interrupted, already 6 attempts | Marks it `failed` with an explanation |
| Database or Redis down | Skips the round and tries again a minute later |

`run` first writes a mark in the database (`jobs.worker_job_id = "submitted"`, replaced by the
worker's ID at the first claim; `app/services/submission.py`) and only then talks to Redis. So
work is also resumed if Redis loses it before any worker claimed it, or was down when `run`
was pressed. No migration is needed.

A paper is therefore resumed at most about 6 minutes after a crash: 5 minutes until the
lease ends (it was 12), and up to one minute until the next round. The heartbeat renews the
lease, so a slow model call is not mistaken for a crash.

One round by hand, from `services/api`: `python -m app.recovery --once [--batch BATCH_ID]`.
Tests: `tests/recovery/test_auto_recovery.py`. Load test: `batch-load-test.md`.

### Interruption and duplicates (Week 5, #23)

Calling `run` again also resumes a batch. Papers that were never started run at once. The
paper the dead worker was reading runs once its lease has expired; until then `run` leaves
it alone, because its worker may only be slow. Finished papers are never read again.

`tests/recovery/test_batch_restart.py` checks this with committed PostgreSQL records,
real Redis and RQ, and worker processes that are killed. Only the model is fake, and
the lease is expired by hand instead of waiting:

| Interruption or duplicate | Checked result |
|---|---|
| Worker killed during the model call, 5-paper batch | All 5 finish; only the interrupted paper is read twice |
| Worker killed after the answer, before saving | Finishes without a second model call |
| Worker killed between taking a job and claiming it | `run` queues it again and the batch finishes |
| Batch checked while a paper waits for its automatic retry | Paper is `queued`; the batch is not complete |
| Redis queue lost | `run` restores it and the batch finishes |
| `run` pressed 4 times; same batch created twice | One job and one model call per paper |
| 4 workers on the same paper | 1 finishes, 3 are skipped |
| Frozen worker wakes after another finished the paper | It cannot overwrite the result |

In the tests that save results, each paper ends with exactly one saved extraction.

Batches of 20 to 60 papers, with a fake model and with Qwen: `batch-load-test.md`.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `EXTRACTION_QUEUE` | `default` | RQ queue (the Compose worker listens on `default`) |
| `EXTRACTION_MAX_ATTEMPTS` | `3` | Automatic tries per paper for transient errors |
| `EXTRACTION_RETRY_DELAY` | `10` | First backoff in seconds (×3 each time) |
| `EXTRACTION_LEASE_SECONDS` | `300` | How long a paper stays reserved after its worker's last sign of life (30 to 3600) |
| `RECOVERY_INTERVAL` | `60` | Seconds between two recovery rounds |
| `RECOVERY_MAX_ATTEMPTS` | `6` | Attempts after which an interrupted job is marked failed |
| `EXTRACTION_HEARTBEAT_SECONDS` | lease / 3 | Lease renewal interval during a model call |
| `EXTRACTION_JOB_TIMEOUT` | `3600` | RQ job timeout |
| `EXTRACTION_MODEL` | `CHAT_MODEL`, else `qwen3.5:4b` | Model that fills the table; without it, `OLLAMA_MODEL` answers |
| `OLLAMA_MODEL`, `OLLAMA_NUM_CTX`, `OLLAMA_TIMEOUT`, `OLLAMA_URL` | see concept-graph.md | Model settings |

## Run it

Demo on PDFs, without Redis (PostgreSQL + migrations + Ollama needed), from `services/api`:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://fahemni:PASSWORD@127.0.0.1:5432/fahemni"
..\..\.venv\Scripts\python -m scripts.batch_extraction_demo tests\fixtures\sample_experiment_paper.pdf tests\fixtures\sample_concept_paper.pdf tests\fixtures\sample_blank_page.pdf
..\..\.venv\Scripts\python -m scripts.batch_extraction_demo a.pdf b.pdf --field model="Model evaluated" --field dataset="Evaluation dataset"
```

Full stack: `docker compose up --build -d`, create the collection and batch (above),
then `POST …/run`; the Compose `worker` service processes the queue.

## Tests

```powershell
python -m pytest tests/test_extraction_builder.py tests/test_extraction_worker.py tests/test_extraction_runs_api.py -v
python -m pytest tests/recovery/test_batch_restart.py tests/recovery/test_batch_load.py -v
```

The model is faked; PostgreSQL is needed for the worker/API tests, Redis is not
(the queue is faked). The restart and load tests also need Redis (`REDIS_URL`).

## Recorded real-model run

`qwen2.5:3b`, prompt `extraction-v3`, fields task/model/dataset/accuracy/optimizer,
three sample PDFs (`tests/fixtures`, original texts written for Fahemni):

| Paper | Outcome |
|---|---|
| `sample_blank_page.pdf` | failed alone: "The paper has no extractable text." |
| `sample_concept_paper.pdf` (no experiments) | finished, 2.8 s; fields correctly `not_reported` |
| `sample_experiment_paper.pdf` (3 results) | finished, 14.8 s; **3 linked rows**: Review Sentiment 84.1 %, Review Sentiment 90.3 %, News Topics 88.7 % |

Batch progress: 2 finished, 1 failed, 100 % done.

Precision, recall and F1 on five labelled papers: `extraction-evaluation.md` (Week 5, #23).

## Known limitations

- **Batches submitted before this version** have no mark that `run` was pressed. If Redis loses
  such a batch before any paper has begun, press `run` again.
- **Model column missing with Qwen 3B.** In the recorded run the model did not name
  the model per experiment (saved as `not_reported`) and skipped the optimizer
  (saved as `needs_review`). Nothing false was saved, but recall is low; compare with
  `qwen2.5:7b` (model choice is Rana's).
- **At most 8 fields per batch** (`MAX_FIELDS` in `app/extraction/builder.py`).
  Experiment numbers only mean something inside one model reply, so all fields are
  extracted in one call. Splitting them over calls could link a result to the wrong
  model or dataset. Storage accepts up to 200 fields when a batch is created; the
  limit is enforced when the batch is run.
- **Values are checked for presence, not meaning.** A value that appears in its quote
  is accepted even if it belongs to a different experiment.
- **Evidence retrieval:** long papers are cut to the context budget; Rana's evidence
  retrieval (#12) should choose the passages per field.
- **One result per collection/paper** (storage rule): re-running with a new prompt
  needs a new collection until versioning is designed.
- **Concept graph** still runs in the request; moving it onto this worker is a follow-up.
