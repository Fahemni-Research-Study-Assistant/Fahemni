# Fahemni — Week 7 Final Ingestion and Access Evaluation

**Issue:** #31 — Final ingestion evaluation  
**Owner:** Wesal  
**Scope:** Backend, web-first ingestion and paper access  
**Test branch:** `feat/week7-final-ingestion-evaluation`

## 1. Objective and acceptance criteria

Demonstrate reproducible final import/access behavior and edge cases, document API/data contracts and known limitations, and deliver tests and this report in a reviewed PR. The final Week 7 suite is independent of unmerged Week 4–6 PRs.

## 2. Environment and reproducible commands

Run from `services/api` with the `ai` Python 3.11 environment, a **disposable, migrated** PostgreSQL test database, and locally accessible Redis. Do not commit credentials or production/private documents.

```bash
# Example local-shell settings; set DATABASE_URL using your existing secret environment,
# ensuring it targets the dedicated fahemni_wesal_test database.
export REDIS_URL='redis://127.0.0.1:6379/0'

python - <<'PY'
import os
from sqlalchemy.engine import make_url
assert make_url(os.environ['DATABASE_URL']).database == 'fahemni_wesal_test', 'Refusing non-test DB'
print('Test database verified.')
PY

python -m pytest tests/test_week7_final_ingestion_evaluation.py -v --tb=short
python -m pytest tests/ -q --tb=short
```

If Redis is absent, from repository root run `docker compose up -d --wait redis`; confirm host port using `docker compose port redis 6379`. Never use `redis:6379` from host Python unless its hostname resolves outside Docker.

## 3. Recorded baseline (before Week 7 tests)

The user ran the full backend suite on the Week 7 branch before adding this evaluation:

| Check | Result |
|---|---|
| Backend baseline | **449 passed, 2 skipped, 0 failed** |
| Environment | Host Python 3.11, PostgreSQL test DB, local Redis |
| Warning | FastAPI telemetry's OpenTelemetry deprecation warning |
| Week 7 additional evaluation | **15 passed, 0 failed** |

The baseline excludes unmerged Week 5 and Week 6 suites because this branch was created from `main`. Cached `.pyc` entries are not tracked source tests.

## 4. Deterministic final evaluation matrix

The additional `services/api/tests/test_week7_final_ingestion_evaluation.py` scenarios test:

| Area | Procedure | Expected outcome |
|---|---|---|
| PDF roundtrip | Upload sanitized 3-page fixture and GET stored paper | 200, three passages, stable page numbers and source IDs |
| Duplicate identity | Repeat upload with changed filename | Original paper UUID reused, duplicate reported |
| Blank page | Upload sanitized blank-page fixture | Page kept; extracted text empty |
| DOI acquisition | Mock Crossref/PDF download; compare DOI variants with local upload | Shared canonical paper UUID and one PDF acquisition |
| arXiv versions | Mock metadata/PDF download; submit two versions | One canonical paper UUID and one PDF acquisition |
| Invalid bytes | Empty, non-PDF, malformed PDF | Controlled 422 |
| Unsupported MIME | Plain text upload | Controlled 415 |
| Paper access errors | Malformed and unknown UUID | 422 and 404 |
| Remote timeout | Mock upstream failure | 502 without sensitive exception text |
| Import lifecycle | Create import and read progress in Redis | 201 and 200 with correct pending/processed counts |
| Missing import session | GET unknown import ID | 404 |
| Redis outage | Inject Redis connection error | 503 without exception-string leak |

External network calls are mocked to make tests deterministic; local PostgreSQL and Redis remain integration dependencies. The integration tests use sanitized repository fixtures and transient identifiers. The new Redis lifecycle test deletes only the keys it created.

## 5. API and data contracts covered

- `POST /papers` accepts multipart `file` with PDF MIME type; returns `paper_id`, `status` (`stored` or `duplicate`), and `page_count` on success. Invalid data returns 422; unsupported MIME returns 415.
- `GET /papers/{paper_id}` returns stored `passages` with `passage_id`, `passage_number`, `page_number`, `source_id`, and `text`. Invalid UUID returns 422 and absent paper 404.
- `POST /papers/import` accepts exactly one of `doi`, `arxiv_id`, or `url`; the tests mock external lookup/acquisition. A transport failure returns 502.
- `POST /papers/imports` accepts `{ "total": positive_integer }` and returns a new import session (201); `GET /papers/imports/{import_id}` returns progress. An unavailable progress service returns 503.
- Source anchor representation: `<paper UUID>:p<1-based page number>`. The test checks page-order and identity consistency; it does not claim OCR accuracy.

## 6. Known limitations

1. The deterministic evaluation replaces external DOI/arXiv network operations with mocks. It **does not prove live availability or copyright/access rights** of arbitrary papers.
2. Fixture-driven ingestion does not measure OCR quality, complex layout fidelity, tables, equations, or scanned-only PDFs.
3. A `200` API response verifies the tested payload contract, not production throughput or resilience under sustained load.
4. Paper ingestion and queued import-service tests use a local migrated PostgreSQL database and local Redis; do not run them against production.
5. Issue #26 (Week 6) independently requires verification of paper-independent general study mode; this final ingestion evaluation does not establish that feature.
6. PRs #74 (Week 4) and #77 (Week 5) were submitted separately. This Week 7 branch should not claim that their unmerged tests are part of its CI suite.

## 7. Final results (fill in after executing)

| Check | Actual result |
|---|---|
| Targeted Week 7 tests | 15 passed, 0 failed, 1 warning (1.07s) |
| Full backend regression | 464 passed, 2 skipped, 0 failed, 1 warning (17.56s) |
| PR link | https://github.com/Fahemni-Research-Study-Assistant/Fahemni/pull/79 |
| CI status / reviewer approval | 14 GitHub Actions checks passed on the previously reviewed commit; approved by Salma-Mohamedd. Final CI recheck required after latest push. |

## 8. Release note and submission

Adds deterministic, repeatable final ingestion/access checks and documents expected API responses and limitations. Submit the test file and report through a PR referencing `Closes #31` **only when** all acceptance criteria are met, including passing CI and review. No `.env`, credentials, private PDFs, downloaded model weights, `.bak` files, or cached `.pyc` files are included.


## Pull Request and CI Verification

- Pull request: https://github.com/Fahemni-Research-Study-Assistant/Fahemni/pull/79
- Reviewer: Salma-Mohamedd
- Review decision: Approved
- GitHub Actions: 14 checks passed, 0 failed, 0 pending
- Targeted evaluation: 15 tests passed
- Full backend baseline: 464 passed, 2 skipped, 0 failed

### Final Integration Verification

The Week 7 branch includes the latest fetched main, including the merged
Week 5 and Week 6 changes.

Final local verification:

- Week 7 targeted evaluation: 15 passed.
- Full integrated backend suite: 624 passed, 2 skipped, 0 failed.
- Ruff lint: all checks passed after fixing import ordering.
- One non-blocking OpenTelemetry deprecation warning.
- PostgreSQL and Redis were used as local integration dependencies.
- External DOI/arXiv responses were mocked for deterministic testing.

Integration verification completed successfully.