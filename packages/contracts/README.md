# Fahemni API Contracts

Base URL for development:
http://localhost:8000

Frontend proxy prefix:
/backend

## Implemented

GET /health

Response:
{
  "status": "ok",
  "service": "fahemni-api"
}

POST /papers/{paper_id}/concept-graph
- Builds and returns the paper's ConceptGraph (schema 1.1) with the local model
- 404 unknown paper; 502 unusable model reply; 503 database or Ollama unavailable
- Owner: Rama
- Details: docs/api/concept-graph.md

POST /collections/{collection_id}/batches/{batch_id}/run
- Enqueues the batch's waiting papers on the extraction worker (safe to repeat)
- POST .../stop cancels waiting papers; POST .../retry-failed re-queues failed papers; GET .../progress reports counts and per-paper state
- Owner: Rama
- Details: docs/api/batch-extraction.md

## Proposed contracts — not yet implemented

POST /papers
- Upload PDF
- Returns paper ID and processing status
- Owner: Wesal

GET /papers/{paper_id}
- Returns paper metadata and processing status
- Owners: Wesal, Salma

POST /jobs
- Starts an asynchronous operation
- Owner: Rama

GET /jobs/{job_id}
- Returns status, progress and error information
- Owners: Rama, Salma

## Shared rules

1. JSON request and response bodies unless uploading files.
2. UUID strings for resource identifiers.
3. Consistent HTTP status codes.
4. Explicit validation error responses.
5. Document every endpoint in FastAPI OpenAPI.
6. Never assume an endpoint exists until its owner implements it.
7. Agree on schema changes before merging integration PRs.

## Implemented Week 4 audio storage (Salma, #19)

- POST/GET `/papers/{paper_id}/audio-records`: persist/list audio requests.
- GET `/audio-records/{audio_id}`: reopen transcript, sources and durable job state.
- POST `/audio-records/{audio_id}/complete`: multipart audio file + JSON payload.
- GET `/audio-records/{audio_id}/content`: stored audio bytes and single byte ranges.
- Reuses `/workflow-jobs/{job_id}` claim/checkpoint/fail/retry interfaces.
- JSON contracts: `audio-persistence.schema.json`.
- Handoff, validation, limits and backup commands: `docs/api/week4-audio-persistence.md`.
- Uses the `{text, sources}` format in Wesal's pending #52 without requiring its merge.

## Implemented Week 4 audio jobs (Rama, #18)

- POST `/audio-records/{audio_id}/run`: enqueue a waiting audio request on the RQ worker (safe to repeat).
- POST `/audio-records/{audio_id}/retry`: re-queue a failed request.
- GET `/audio-records/{audio_id}/progress`: status, stage, done/total, percent, attempts, error.
- POST `/audio-jobs/recover`: re-queue waiting and abandoned audio jobs after a restart.
- Speech engine plug-in (`AUDIO_SYNTHESIZER`); a silent fake is used until #20 provides Piper/FFmpeg.
- Details: `docs/api/audio-jobs.md`.

## Concept-map evaluation (Rama, #18)

- Answer-key format `GoldGraph` (`app/concepts/evaluation.py`) and three keys in `services/api/tests/fixtures/concept_eval/`.
- `python -m scripts.concept_eval`: scores concept graphs (concepts and prerequisite links). No API endpoint.
- Details and baseline: `docs/api/concept-map-evaluation.md`.
