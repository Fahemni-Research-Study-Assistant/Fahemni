# Batch extraction load test

Week 5, GitHub #23 (owner: Rama). Batches of 20 to 60 papers go through the real API,
PostgreSQL, Redis/RQ and separate worker processes. Script:
`services/api/scripts/batch_load_test.py`.

Each batch contains different generated PDFs and one blank page that must fail alone.
The script checks that every finished paper has exactly one saved result, compares the
saved values with the known answers, and then deletes its own records.

## Results

Recorded on 25 December 2026: Windows 11, 16 logical processors, NVIDIA RTX A2000 Laptop GPU.
In every batch only the blank page failed, and no paper had two results.

### Real model: `qwen2.5:3b`, 1 worker

| Papers | Finished | Failed | Time | Papers/min | Per paper: median, max | Precision / recall / F1 | Linked results |
|---|---|---|---|---|---|---|---|
| 20 | 19 | 1 | 7 min 40 s | 2.6 | 21.4 s, 43.1 s | 1.0 / 0.98 / 0.99 | 38 of 38 |
| 50 | 49 | 1 | 23 min 47 s | 2.1 | 17.4 s, 65.2 s | 1.0 / 0.954 / 0.977 | 93 of 98 |

No paper needed a retry. The computer was also used for other work during the 50-paper
batch, so its speed is approximate.

### Fake model (0.5 s per paper), 4 workers

This measures the queue, database and recovery without waiting for a model. Every tenth
paper first gets a simulated "Ollama is busy" error. In the 60-paper batch all four
workers are killed after a third of the papers.

| Papers | Finished | Failed | Time | Papers/min | Extra attempts | Workers killed |
|---|---|---|---|---|---|---|
| 20 | 19 | 1 | 5.1 s | 234 | 2 | 0 |
| 35 | 34 | 1 | 9.0 s | 234 | 3 | 0 |
| 60 | 59 | 1 | 14.6 s | 247 | 10 | 4 |

The 60-paper batch with killed workers was repeated six more times. All seven runs
finished, with every value correct.

The progress endpoint answered in 17 to 29 ms (median per batch). The slowest single
answer in these batches took 421 ms.

## Bugs found by this test, now fixed

1. **Batch reported complete too early.** A paper waiting for its automatic retry was
   saved as `failed`. It is now `queued` while it waits.
2. **Paper stuck in the queue.** If a worker died after taking a job from Redis but before
   claiming it, `run` did nothing. It now queues the paper again.

Tests: `tests/recovery/test_batch_restart.py` (both bugs) and
`tests/recovery/test_batch_load.py` (a 12-paper version of this load test).

## Run it

PostgreSQL (with migrations) and Redis are needed. Use a separate test database. From
`services/api`:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@127.0.0.1:5432/fahemni_test"
$env:REDIS_URL = "redis://127.0.0.1:6379/0"
..\..\.venv\Scripts\python -m scripts.batch_load_test --sizes 20 35 60 --workers 4 --crash --out load.json
..\..\.venv\Scripts\python -m scripts.batch_load_test --real --sizes 20 50 --out load-qwen.json
```

## Limits of this test

- **The scores are not a quality measurement.** The papers are short, simple and alike.
  For quality on labelled papers see `extraction-evaluation.md`.
- **Real papers are longer**, so Qwen will need more time for each one.
- The leases of killed workers are expired by hand. In normal use, `run` can only resume
  those papers after the lease ends (12 minutes by default).
- The total time includes starting the workers. The per-paper time covers only the last
  attempt.
- Workers were not killed during a real Qwen batch, and Qwen was tested with one worker.
