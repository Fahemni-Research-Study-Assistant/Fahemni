# Audio jobs: orchestration, progress, retry and recovery

Week 4, GitHub #18 (owner: Rama), first task: "Audio job orchestration,
progress/retry". The second task, concept-map evaluation fixtures, is separate work.

A student asks Fahemni to read a selection, section or paper aloud, or to make a
podcast. Turning text into speech is slow, so it runs as a background job. This
workstream starts those jobs on the RQ worker, reports their progress, retries
failures and picks up jobs left behind by a crashed worker.

Storage and the durable job state are Salma's (#19,
`docs/api/week4-audio-persistence.md`, section "Worker integration - Rama, issue #18").
The speech engine (Piper/FFmpeg, #20) and podcast scripts (#17) are not in the repo
yet, so the worker uses a **silent fake engine** behind a plug-in interface.

## Flow

```text
POST /papers/{pid}/audio-records   (Salma)  save the request -> one queued audio job
POST /audio-records/{aid}/run      (Rama)   enqueue it on RQ (safe to repeat)
RQ worker:
  claim the job (lease), read the input and sources from the database
  checkpoint "synthesizing" (done 0 of N)
  synthesize; a heartbeat renews the lease and saves progress meanwhile
  checkpoint "synthesized" (size, format, segments)
  complete: audio file + transcript + finished status in one transaction (Salma)
  on error: fail; if the engine was unavailable, straight back to queued, then retry after a wait
GET  /audio-records/{aid}/progress (Rama)   status, stage, done/total, %, attempts, error
POST /audio-records/{aid}/retry    (Rama)   re-queue a failed request
POST /audio-jobs/recover           (Rama)   re-queue waiting and abandoned jobs after a restart
GET  /audio-records/{aid}/content  (Salma)  play the saved audio (#20)
```

| File | Role |
|---|---|
| `app/audio/synth.py` | `Synthesizer` interface, `FakeSynthesizer`, `AUDIO_SYNTHESIZER` selection |
| `app/audio/worker.py` | RQ job: claim, checkpoint, heartbeat, complete, fail, retry |
| `app/audio/dispatch.py` | Puts jobs on the RQ queue; finds waiting jobs for recovery |
| `app/routers/audio_jobs.py` | run, retry, progress and recover endpoints |
| `scripts/audio_job_demo.py` | End-to-end demo through real Redis and an RQ worker |

The lease heartbeat and transaction helpers are reused from the Week 3 extraction
worker (`app/extraction/worker.py`).

## API

### `POST /audio-records/{audio_id}/run`

Enqueues the request if it is waiting: `queued`, or `started` with an expired lease
(its worker died). Calling it again does nothing extra.

```json
{"audio_id": "…", "job_id": "…", "status": "queued", "enqueued": true,
 "rq_job_ids": ["audio-<job_id>-r0"]}
```

`enqueued` is `false` for finished audio and for a job a live worker is running.
409 if the request failed (use `/retry`). 404 unknown record. 503 Redis unavailable.
Nothing is lost on 503: the job stays queued, so run again.

### `POST /audio-records/{audio_id}/retry`

Only for `failed` requests: sets the job back to `queued` (Salma's retry, the saved
sources and checkpoint are kept) and enqueues it. 409 for any other status, so
finished audio is never generated twice.

### `GET /audio-records/{audio_id}/progress`

```json
{
  "audio_id": "…", "job_id": "…",
  "status": "started", "stage": "synthesizing",
  "done": 1, "total": 2, "percent": 50,
  "attempts": 1, "synthesizer": "fake-silent",
  "error": null, "lease_expires_at": "…",
  "content_url": null, "checked_at": "…"
}
```

- `status`: `queued`, `started`, `finished` or `failed` (Salma's job status).
- `stage`: `synthesizing` while speech is generated, `synthesized` once the audio
  exists. `done`/`total` count the steps the engine reports. The fake counts source
  slices.
- `percent`: 0 until started, at most 99 while running, 100 only after the audio is
  saved.
- `content_url` appears when the audio is saved. Give it to the player (#20).

### `POST /audio-jobs/recover?limit=500`

Re-queues every audio job that is `queued`, or `started` with an expired lease.
Call it after the API or worker restarts, or on a schedule. Safe to repeat. Jobs
already waiting in RQ are not queued twice, and the database lease lets only
one worker run a job.

The database decides whether a job was abandoned, not RQ, which can keep calling a job
"started" long after its worker died. If the RQ job for the current revision is no
longer in the queue, recovery queues a second copy (`…-r<revision>-2`). If the first
worker is alive after all, one of the two is rejected by the lease and exits as "skipped".

## Plugging in the real speech engine

The worker only depends on this shape (`app/audio/synth.py`):

```python
class Synthesizer(Protocol):
    name: str          # stored in progress, e.g. "piper-en_US-amy"
    timeout: float     # longest expected run in seconds; sets the job lease
    def synthesize(self, request: AudioInput, progress) -> SpeechResult: ...
```

- `AudioInput`: `kind`, `podcast_mode`, `text`, `sources` (exact slice texts),
  `generation` (the caller's voice and settings).
- `SpeechResult`: `audio` bytes, `media_type` (`audio/wav`, `audio/mpeg` or
  `audio/ogg`), and `segments` in Salma's completion format
  (`text`, `source_positions`, optional `start_ms`/`end_ms`).
- Call `progress(done, total)` as work advances.
- Raise `SynthesisUnavailableError` when the engine is down or busy (retried
  automatically), and `SynthesisError` for input it cannot handle (fails at once).

Select it with `AUDIO_SYNTHESIZER=package.module:factory`, with no change to the worker.
Read-aloud transcripts must equal the input exactly (Salma's rule). Podcast
transcripts may be a script written by #17.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `AUDIO_SYNTHESIZER` | `fake` | Speech engine: `fake` or `package.module:factory` |
| `AUDIO_MAX_ATTEMPTS` | `3` | Attempts per run when the engine is unavailable |
| `AUDIO_RETRY_DELAY` | `10` | First retry wait in seconds; grows ×3 (10, 30, 90 s) |
| `AUDIO_HEARTBEAT_SECONDS` | lease / 3 | How often a running job renews its lease and saves progress |
| `AUDIO_QUEUE` | `default` | RQ queue (the Compose worker listens on `default`) |
| `AUDIO_JOB_TIMEOUT` | `3600` | RQ time limit per job, in seconds |
| `AUDIO_FAKE_FAIL_FIRST` | `0` | Demo only: the fake fails this many times first |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | Redis server |

The lease is the engine's `timeout` + 120 s, between 300 and 3,600 s (the
fake: 300 s).

## What happens when something goes wrong

| Situation | Behaviour |
|---|---|
| Engine unavailable (`SynthesisUnavailableError`) | Automatic retry with a growing wait, up to `AUDIO_MAX_ATTEMPTS`; then `failed`. While it waits, the job is `queued`, so recovery finds it if the worker dies |
| Input the engine cannot handle, or the engine crashes | `failed` at once with the reason; the user can `/retry` |
| Transcript or audio rejected by storage (422), source changed (409) | `failed` at once; nothing is saved |
| Slow speech generation | The heartbeat renews the lease, so the job is not handed to another worker |
| Worker crashes | The lease expires; `/run` or `/audio-jobs/recover` queues it again and a new worker claims it |
| Worker dies after taking a job from Redis, before claiming it | `/run` or `/audio-jobs/recover` queues it again, even while RQ says "started" |
| Slow worker wakes after another one took over | Its writes are rejected ("lost"); the saved audio is not replaced |
| The same job queued twice | Not queued again while waiting in RQ; a duplicate that runs is rejected by the lease ("skipped") |
| Redis down | 503 from the endpoints; the job stays queued in PostgreSQL |

## Run it

Tests (from `services/api`; PostgreSQL like the other API tests; no Redis or speech
engine):

```powershell
python -m pytest tests/test_audio_synth.py tests/test_audio_jobs.py -v
```

Recovery through real Redis and RQ. These tests kill real worker processes and delete
their own records. PostgreSQL (`DATABASE_URL`) and Redis (`REDIS_URL`) must be running:

```powershell
python -m pytest tests/recovery/test_audio_recovery.py -v
```

| Interruption | Checked result |
|---|---|
| Worker killed during speech, RQ still says "started" | Protected until the lease expires, then recovered and finished on attempt 2 |
| Next worker killed before claiming the recovered job | Queued again and finished |
| Worker killed while taking the job from Redis | Queued again and finished |
| Recovery called repeatedly | One queued copy, one speech call |
| Four workers on the same abandoned job | 1 finishes, 3 are skipped |
| Frozen worker wakes after another one finished | It cannot replace the result |

Demo through real Redis and an RQ worker (PostgreSQL with migrations, Redis running).
It saves real records in `DATABASE_URL`, so do not point it at the database the tests
use: some audio storage tests count every audio record.

```powershell
cd services/api
python -m scripts.audio_job_demo tests/fixtures/sample_concept_paper.pdf --out demo.wav
python -m scripts.audio_job_demo tests/fixtures/sample_concept_paper.pdf --fail-first 1
python -m scripts.audio_job_demo tests/fixtures/sample_concept_paper.pdf --simulate-crash
```

Recorded local run (16 December 2026, Windows, PostgreSQL 17 and Redis 7 in Docker):

| Demo | Result |
|---|---|
| Normal | `finished`, 100 %, attempts 1; second `/run` did not enqueue again; 7,564-byte WAV saved |
| `--fail-first 1` | `finished` on attempt 2 (automatic retry) |
| `--simulate-crash` | Abandoned job re-queued by `/audio-jobs/recover`, `finished` on attempt 2 |

## Known limitations

- **The audio is silent.** No real speech engine is connected yet. The fake proves the
  pipeline, not speech quality or Piper/FFmpeg.
- **Podcasts read the input.** The fake does not write scripts. That is #17.
- **A crash repeats the speech call.** Audio is too large for the 32 KiB checkpoint,
  so a restarted job generates it again. Completion itself is atomic, so a job is never
  half saved.
- **Recovery is not automatic.** Something must call `/audio-jobs/recover` after a
  restart (or `/run` per record). The Compose worker command was not changed. Running
  recovery at worker start-up should be agreed with the Compose owner.
- **Progress is coarse.** The fake reports one step per source slice. A real engine
  decides its own steps.
- **Lease and RQ timeout are separate.** A job longer than `AUDIO_JOB_TIMEOUT` is
  stopped by RQ and recovered later through its expired lease.
