# Week 6 — General Study Scope, Paper Access, and Import Hardening

**Fahemni Backend · Issue #26 · Evaluation date: 2026-12-25**

## Objective and Status

Week 6 focuses on three backend requirements:

1. Implement a paper-independent general study mode.
2. Validate safe handling of invalid, missing, or inaccessible papers.
3. Verify import and study API behavior when database or Redis dependencies fail.

**Implementation status: Complete and locally verified.**

The general study endpoint is implemented. The targeted regression tests and full backend suite were rerun successfully against baseline `817a991` on 2026-12-29.

## Verified Results

Run from `services/api`:

```bash
export REDIS_URL="redis://127.0.0.1:6379/0"

python -m pytest tests/test_week6_import_hardening.py -v --tb=short
python -m pytest tests/test_general_study_api.py -v --tb=short
python -m pytest tests/ -q --tb=short
```

Latest verified local results (2026-12-29):

| Test Suite | Passed | Failed | Skipped |
|---|---:|---:|---:|
| Week 6 import hardening | 19 | 0 | 0 |
| General study API | 14 | 0 | 0 |
| Full backend regression suite | 789 | 0 | 7 |

Earlier verification reported a non-blocking OpenTelemetry deprecation warning. The latest execution log records current warnings and skip reasons.

The latest results were obtained using isolated PostgreSQL 17 and Redis 7 containers after applying database migrations. The targeted test files also passed Ruff lint checks.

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

The Week 6 backend has been reverified. The corrective documentation changes remain subject to GitHub CI, reviewer approval, and merge.
## Corrective Verification Scope

This verification covers the backend implementation and its
automated regression tests.

General study frontend integration has been implemented and verified using synthetic browser API responses.
Live Ollama answer quality, live infrastructure outage recovery,
and remaining skipped-test limitations are not established by
this backend verification.


## General Study Frontend Verification

The workspace General Study panel supports questions without
an uploaded paper, validates the API response, rejects unexpected
citations, and provides loading, cancellation and retry controls.

Verification completed:

- Frontend ESLint checks.
- Frontend unit test suite.
- Production Next.js build.
- TypeScript validation.
- Four general study browser scenarios in Chromium and Firefox.
- Full browser regression in Chromium and Firefox.
- Production dependency audit.

Browser tests use synthetic API responses. They do not establish
live Ollama answer quality or server-side inference cancellation.
WebKit and live end-to-end integration remain separate verification
tasks.
