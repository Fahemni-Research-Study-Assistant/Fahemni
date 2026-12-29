# Week 5 — Acquisition and Parsing Evaluation

**Fahemni backend — Issue #21**

## Scope

This evaluation covers PDF ingestion and retrieval, stable page-level source links, identifier normalization and duplicate behavior for DOI/arXiv acquisition, invalid PDF handling, invalid import requests, upstream download failures, and missing-paper responses.

## Environment and reproducibility

Run from `services/api` with the backend Python dependencies installed, a migrated **disposable test PostgreSQL database**, and local Redis if running the entire backend regression suite. Never run tests using production data or production databases.

Confirm `DATABASE_URL` points to the intended disposable test database (the local workflow used `fahemni_wesal_test`). If using locally hosted Redis from the terminal, set `REDIS_URL=redis://127.0.0.1:6379/0` as appropriate to the Docker Compose port mapping.

```bash
python -m pytest tests/test_week5_ingestion_evaluation.py -v --tb=short
python -m pytest tests/ -q --tb=short
```

The evaluation relies on the repository's existing sanitized fixture `services/api/tests/fixtures/sample_multi_page.pdf`. DOI and arXiv lookups and remote PDF acquisition are mocked for deterministic behavior. It does **not** validate live network availability of Crossref, arXiv, or arbitrary publisher sites.

## Recorded Week 5 evaluation results

Final corrective verification against baseline `d98b096` (Python 3.11.16, pytest 9.2.0): **18 passed, 0 failed, 0 skipped, 0.56 s** for `tests/test_week5_ingestion_evaluation.py`.

| Evaluation | Test coverage | Observed result |
| --- | --- | --- |
| PDF extraction and stored source links | 3 pages; exact expected text on all 3 pages; source IDs and page numbers verified after retrieval | Passed |
| Duplicate local PDF | Re-upload identical bytes under another filename, assert one paper identity | Passed |
| DOI normalization and cross-entry duplicate identity | DOI URL vs DOI string; local upload of matching PDF; mock remote acquisition | Passed |
| arXiv canonical identity | Version suffixes v2/v3 mapped to one record; mock acquisition | Passed |
| Invalid PDF input | Empty bytes, non-PDF content, malformed PDF, wrong content type | 4 passed; HTTP 422/415 as expected |
| Invalid remote identifier requests | Missing identifier, conflicting DOI/arXiv, malformed DOI, invalid arXiv | 4 passed; HTTP 400 as expected |
| Remote transport timeout | Mocked timeout handling | Passed; HTTP 502 as expected |
| Missing paper | Unknown UUID | Passed; HTTP 404 as expected |
| Full-text access classification | Mocked HEAD responses: PDF 200 → accessible, 403 → restricted, 404 → unavailable, HTML 200 → unknown | 4 passed; all expected classifications verified |

**Final backend regression:** 789 passed, 7 skipped, 0 failed, 0 errors (193.29 s). Executed against freshly migrated disposable PostgreSQL 17 and isolated Redis 7.

## API/data contracts observed in tests

- `POST /papers` accepts multipart file uploads and returns a `paper_id` and status, including `stored` or `duplicate`.
- `GET /papers/{paper_id}` returns the paper identifier, `page_count`, and `passages` with `page_number`, `source_id`, and extracted `text`. Expected page anchor format in this evaluation: `<paper_id>:p<page_number>`.
- `POST /papers/fulltext/check` accepts `{ "url": "https://..." }` and returns a status (`accessible`, `restricted`, `unavailable`, `unknown`) and final URL. Access checks use HEAD and do not download the file.
- `POST /papers/import` accepts JSON using supported DOI/arXiv/URL identifier forms. Duplicate imports return `status: duplicate` and the existing `paper_id`.
- Verified error statuses in these cases: invalid file 415/422, invalid import identifier 400, remote transport failure 502, paper not found 404.

These contracts describe the tested scenarios, not a comprehensive OpenAPI specification.

## Known limitations / follow-up

- External DOI/arXiv lookup and PDF download were mocked; perform separately approved network-enabled checks for live provider behavior, response latency, access restrictions, and rate limits.
- One third-party FastAPI/OpenTelemetry deprecation warning remains; it does not fail these tests.
- A successful HEAD response does not guarantee that a later GET download succeeds; redirect and network errors remain separate concerns.
- Results are for the local disposable test database and sample fixture. Large PDFs, scanned/image-only PDFs, encrypted PDFs, rotated text, poorly structured files, and real-world publisher restrictions are not comprehensively benchmarked by this 18-case suite.
- All four access-classification scenarios were rerun successfully. Live external-provider verification remains separate from this deterministic evaluation.

## GitHub release note

Added deterministic acquisition-and-parsing regression coverage for DOI/arXiv normalization, deduplication, stable page anchors, malformed files, invalid requests, timeout handling, paper-not-found responses, and all four full-text access classifications. No private PDFs, secrets, model weights, or external live-network calls are required by this evaluation suite.
