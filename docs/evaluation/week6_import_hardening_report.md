# Week 6 — General Study Scope, Paper Access, and Import Hardening

**Fahemni Backend · Issue #26 · Evaluation date: 2026-12-25**

## Objective and Status

Week 6 focuses on three backend requirements:

1. Implement a paper-independent general study mode.
2. Validate safe handling of invalid, missing, or inaccessible papers.
3. Verify import and study API behavior when database or Redis dependencies fail.

**Implementation status: Complete and locally verified.**

The general study endpoint is implemented, and all targeted regression tests passed. Final integration remains subject to GitHub CI, reviewer approval, and merging PR #78.

## Verified Results

Run from `services/api`:

```bash
export REDIS_URL="redis://127.0.0.1:6379/0"

python -m pytest tests/test_week6_import_hardening.py -v --tb=short
python -m pytest tests/test_general_study_api.py -v --tb=short
python -m pytest tests/ -q --tb=short
```

Previously verified local results:

| Test Suite | Passed | Failed | Skipped |
|---|---:|---:|---:|
| Week 6 import hardening | 19 | 0 | 0 |
| General study API | 14 | 0 | 0 |
| Full backend regression suite | 482 | 0 | 2 |

One non-blocking OpenTelemetry deprecation warning was reported.

These results were recorded before the latest documentation and lint corrections. The full suite should be rerun before finalizing the PR.

## General Study Mode

### Implemented Endpoint

`POST /study/ask`

The endpoint supports general educational questions without requiring a research paper.

Unlike paper-scoped study endpoints, general study mode does not require:

- A paper identifier or uploaded PDF
- Paper retrieval or FAISS indexing
- Database-backed paper context

Instead, it generates answers through the configured Ollama language model.

### Verification

The general study API has 14 automated tests covering the endpoint's request handling and error scenarios.

Test file:

`services/api/tests/test_general_study_api.py`

### Limitations

- General study responses are not grounded in uploaded paper evidence.
- No paper-specific source citations are provided.
- The configured Ollama service must be available for live answer generation.
- Model-generated answers can contain factual inaccuracies.
- Automated API tests do not establish the educational or factual quality of generated responses.

## Paper Access and Import Hardening

### Tested API Contracts

| Scenario | Expected HTTP Status |
|---|---:|
| GET `/papers/{paper_id}` for a missing paper | 404 |
| GET `/papers/{paper_id}/notes`, `/jargon`, `/concepts`, `/saved-concept-graph` for missing papers | 404 |
| Malformed paper UUID on tested endpoints | 422 |
| Simulated paper, study, or RAG database failure | 503 |
| POST `/papers/imports` with invalid `total` (0, -1, 100001) | 422 |
| GET `/papers/imports/{import_id}` or `/files` for missing sessions | 404 |
| Simulated import-progress Redis outage | 503 |
| Simulated import-session Redis outage | 503 |

Database and Redis failures are tested to verify that internal credentials and service hostnames are not exposed.

The import-hardening regression suite contains 19 passing tests.

Test file:

`services/api/tests/test_week6_import_hardening.py`

## Configuration and Dependencies

- Python 3.11 with the backend project dependencies installed.
- Isolated PostgreSQL test database configured through `DATABASE_URL`.
- Local Redis for integration testing, typically `redis://127.0.0.1:6379/0`.
- Ollama configured for general study answer generation.

Credentials must be stored in environment variables or ignored configuration files, never committed to the repository.

## Evaluation Limitations

The Week 6 tests primarily verify API behavior, validation, and error handling.

They do not constitute a security penetration test or a complete live infrastructure outage rehearsal.

Remote DOI/arXiv acquisition is evaluated separately in Week 5.

A `503` response demonstrates controlled failure handling, not automatic service recovery.

## Review and Release Notes

PR #78 includes:

- 19 import-hardening regression tests.
- A paper-independent general study endpoint.
- 14 general study API tests.
- API documentation and known limitations.
- Verification of safe handling for missing papers, invalid requests, and simulated dependency failures.

**Release requirements:** Passing GitHub CI, reviewer approval, and successful integration into `main`.

Issue #26 is considered implementation-complete locally, with final acceptance pending review and merge.