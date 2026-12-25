# Week 6 — General study scope, paper access, and import hardening

**Fahemni backend · Issue #26 · Evaluation date: 2026-12-25**

## Objective and status

Provide reproducible checks for invalid or inaccessible papers and degraded dependencies in the import and study APIs. Paper-access/import hardening tests are **passing**. The **paper-independent general study mode** requirement is **not yet demonstrated by these tests** and requires a separate product/API confirmation before Issue #26 is considered completely implemented.

## Verified results

Run from `services/api` in the repository root environment:

```bash
python -m pytest tests/test_week6_import_hardening.py -v --tb=short
python -m pytest tests/ -q --tb=short
```

User-reported local execution on 2026-12-25:

| Run | Passed | Failed | Skipped | Warning |
|---|---:|---:|---:|---:|
| Week 6 targeted regression | 19 | 0 | 0 | 1 |
| Full backend suite | 468 | 0 | 2 | 1 |

Warning: third-party FastAPI OpenTelemetry logging deprecation, not a failure. These are local results; CI and review are still required.

## Tested API contracts

| Scenario | Expected HTTP status |
|---|---:|
| GET `/papers/{paper_id}` with valid UUID of missing paper | 404 |
| GET `/papers/{paper_id}/notes`, `/jargon`, `/concepts`, `/saved-concept-graph` when paper is missing | 404 |
| Malformed paper UUID on tested endpoints | 422 |
| Paper, study, or RAG database error (simulated) | 503, no internal credential text disclosed |
| POST `/papers/imports` with invalid `total` (0, -1, 100001) | 422 |
| GET `/papers/imports/{import_id}` and `/files` for missing import session | 404 |
| Import progress Redis outage (simulated) | 503, no internal Redis hostname disclosed |
| Import-session creation Redis outage (simulated) | 503, no internal Redis hostname disclosed |

These tests use `pytest` and monkeypatch injected service failures; they do not constitute a complete live outage drill or a security penetration test.

## Configuration and dependencies

- Python 3.11 environment with project API requirements installed.
- Isolated PostgreSQL test database, e.g. `fahemni_wesal_test`, configured via `DATABASE_URL` in SQLAlchemy format.
- Local Redis connection for the full integration suite: `REDIS_URL=redis://127.0.0.1:6379/0` when Docker publishes port 6379 to the host.
- Set environment variables in the shell or a secure ignored environment file; never commit credentials.
- Test file: `services/api/tests/test_week6_import_hardening.py`.

## General study scope and limitations

In the inspected backend snapshot, the saved-study router uses `/papers/{paper_id}` and the RAG endpoints use `/papers/{paper_id}`. The `background` endpoint distinguishes paper evidence from broader context, but still requires a paper identifier. The 19 tests establish safe handling when a paper is missing; **they do not verify a standalone general-study endpoint, UI workflow, or no-paper mode**. Confirm the intended contract with the team; if standalone study without a paper is required, add that capability plus positive and negative tests before marking the full Week 6 objective done.

Additional limitations: remote DOI/arXiv acquisition and live LLM behavior are outside this Week 6 targeted suite; consult the Week 5 evaluation for deterministic acquisition tests. `503` responses are fail-safe behavior, not evidence of automatic recovery. External services and infrastructure may differ from this local test configuration.

## Review and release notes

Adds regression tests for missing papers, malformed identifiers, safe database errors, invalid import sizes, missing import sessions, and Redis outage sanitization. No production behavior is claimed to have changed by this test-only workstream. The report is evidence for tested hardening, not proof of an implemented no-paper study mode.

**Release gate:** Run CI, obtain reviewer approval, confirm the desired general-study contract, and merge a PR referencing `Closes #26` only when the complete acceptance criteria are satisfied. Commit only code, documented procedures, and sanitized fixtures; no secrets, private PDFs, or model weights.
