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
