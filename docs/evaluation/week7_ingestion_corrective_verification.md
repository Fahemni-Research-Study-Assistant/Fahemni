# Week 7 Ingestion Corrective Verification

- Issue: #31
- Verification date: 2026-12-29
- Owner: Wesal Magdy
- Integrated baseline: 89ec9e4
- Status: Corrective ingestion verification completed locally.

## Scope

This report supplements the historical Week 7 final ingestion
evaluation report without modifying its pinned evidence.

Verification covers deterministic ingestion tests, real DOI and
arXiv acquisition, source anchors, duplicate identity, controlled
access failures, invalid uploads and integrated backend regression.

## Environment

- Python 3.11.16
- pytest 9.2.0
- PostgreSQL 17
- Redis 7
- Alembic head: a4190c190004
- PyMuPDF 1.28.2

Live ingestion and deterministic regression verification used
separate disposable databases in the final successful runs.

## Automated verification

| Verification | Passed | Failed | Skipped |
|---|---:|---:|---:|
| Week 7 deterministic ingestion | 15 | 0 | 0 |
| Previously affected duplicate tests | 2 | 0 | 0 |
| Full backend regression | 789 | 0 | 7 |
| V2 metadata regression | 43 | 0 | 0 |

Targeted Ruff lint passed.

The targeted ingestion and duplicate tests overlap with the full
backend regression and are not additional unique test cases.

The clean backend regression completed in 181.79 seconds.

## Live external ingestion

External provider responses were not mocked.

| Measurement | DOI | arXiv |
|---|---|---|
| Paper | seaborn: statistical data visualization | Attention Is All You Need |
| Identifier | 10.21105/joss.03021 | 1706.03762 |
| Metadata lookup | HTTP 200 | HTTP 200 |
| PDF import | HTTP 200 | HTTP 200 |
| Lookup time | 0.606 seconds | 0.351 seconds |
| Import time | 2.432 seconds | 1.590 seconds |
| Extracted pages | 4 | 15 |
| Valid source anchors | 4/4 | 15/15 |
| Stored paper retrieval | Passed | Passed |
| Duplicate identity | Passed | Passed |

All 19 extracted page anchors matched the expected paper
identifier and page-number contract.

The DOI import returned the same stored paper identity for the
canonical DOI, uppercase DOI and DOI resolver URL.

The arXiv lookup returned the versioned PDF URL for v7.
Repeated import returned the same stored paper identity.

The recorded durations are individual smoke-test observations,
not a representative latency benchmark.

## Live access and invalid-input verification

| Scenario | Observed result |
|---|---|
| Non-PDF website | unknown |
| Missing remote source | unavailable |
| Empty PDF | HTTP 422 |
| Non-PDF bytes | HTTP 422 |
| Corrupted PDF | HTTP 422 |
| Unsupported MIME type | HTTP 415 |
| DOI without Crossref PDF link | HTTP 400 |
| Insecure HTTP PDF link | Rejected by HTTPS validation |

The DOI 10.1371/journal.pone.0000308 returned metadata successfully
but did not provide a PDF URL. Import was rejected with the
controlled message "No full-text PDF link available".

Additional candidate checks confirmed that Crossref metadata can
contain insecure HTTP links, absent PDF links or HTTPS links whose
accessibility cannot be confirmed.

No HTTPS, destination validation, redirect or PDF validation
protections were relaxed.

## Regression isolation correction

The initial combined execution produced 787 passed, 2 failed and
7 skipped backend tests.

Both failures concerned canonical arXiv duplicate detection.
The live import had already persisted the same canonical arXiv
identifier used by the deterministic tests, so the mocked
acquisition function was not invoked.

Both affected tests passed against a fresh database. The full
clean regression subsequently passed with 789 passed, zero
failures and 7 skipped.

No application logic or test assertions were changed to obtain
the successful result.

## Evaluation metadata handoff

The integrated v2 metadata verification passed.

All 13 historical evidence fingerprints were preserved.
The 43 metadata regression tests passed.

The v2 catalog reports:

- 10 development PDFs.
- 10 development reference questions.
- 10 reported held-out papers.
- 50 historical held-out question cases.
- 60 combined reference and reported cases.
- 51 distinct question formulations.
- Zero development model cases executed on v2.

These inventory counts do not establish a completed new v2
model evaluation. Dataset release approval remains pending.

The two live smoke-test papers were not added to the evaluation
catalog. No downloaded external PDFs or extracted paper text
are included in this corrective commit.

## Reproduction

From services/api, using migrated disposable PostgreSQL and
Redis instances configured through DATABASE_URL and REDIS_URL:

    python -m pytest tests/test_week7_final_ingestion_evaluation.py -v
    python -m ruff check tests/test_week7_final_ingestion_evaluation.py
    python -m pytest tests/ -q -rs --tb=short

From the repository root:

    python -m scripts.week7_handoff verify
    python -m pytest tests/week7/test_week7_handoff.py -q

For live verification, use a separate disposable database and
the existing API contracts:

- GET /papers/lookup/doi/{doi}
- GET /papers/lookup/arxiv/{arxiv_id}
- POST /papers/import
- GET /papers/{paper_id}
- POST /papers/fulltext/check
- POST /papers

Use the DOI and arXiv identifiers recorded above. Verify successful
storage, page counts, source anchors and repeated-import identity.

External provider availability may change between executions.

## Limitations

- Crossref PDF discovery depends on explicitly supplied PDF links.
- Legacy HTTP PDF links are rejected by the HTTPS-only policy.
- Live restricted-source classification was not independently
  demonstrated; deterministic access-classification tests cover it.
- External paper redistribution permissions were not independently
  verified. No redistribution or dataset inclusion is authorized
  by this smoke-test report.
- One PostgreSQL backup/restore test, one live Ollama test and
  five real-paper evaluation tests remained skipped.
- One FastAPI/OpenTelemetry dependency deprecation warning remains.
- Live ingestion was exercised through FastAPI TestClient, not
  through a deployed browser workflow.
- GitHub CI and review of the corrective branch remain pending.

## Conclusion

The corrective verification demonstrates successful real DOI
and arXiv ingestion, page-level source integrity, duplicate
prevention and controlled rejection of invalid inputs.

The integrated backend regression and v2 metadata checks pass.
Historical evaluation evidence remains unchanged.

The remaining limitations are explicitly recorded rather than
reported as completed verification.
