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
- POST .../retry-failed re-queues failed papers; GET .../progress reports counts and per-paper state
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
