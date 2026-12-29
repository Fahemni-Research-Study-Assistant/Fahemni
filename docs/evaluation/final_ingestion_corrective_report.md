# Final Ingestion Corrective Verification

## Scope

- Owner: Wesal
- Related issues: #1, #6, #11, #16, #21, #26, #31
- Verification date: 2026-12-29
- Tested implementation: 4bd7157
- Branch: fix/wesal-final-hardening

This report consolidates corrective implementation and verification
following the seven-week project audit. Historical evaluation results
are preserved.

## Corrective Work

| Stage | Deliverable |
|---|---|
| Shot 1 | Week 5 ingestion evaluation verification |
| Shot 2A | Week 6 backend verification |
| Shot 2B | General Study frontend integration |
| Shot 3 | Live DOI and arXiv ingestion verification |
| Shot 4A | Backup restoration and ingestion security verification |
| Shot 4B | PDF validation and extraction edge-case tests |
| Shot 4C | Folder and identifier import frontend integration |
| Final | Integrated regression and evidence integrity verification |

## Final Verification Results

| Check | Result |
|---|---|
| Backend regression | 796 passed, 7 skipped |
| Backend runtime | 170.00 seconds |
| Backend failures | 0 |
| Frontend unit tests | 61 passed |
| Chromium regression | 19 passed |
| Firefox regression | 19 passed |
| Dataset handoff tests | 43 passed |
| Independent backup tests | 7 passed |
| Targeted PDF edge-case tests | 13 passed |
| ESLint | Passed |
| Ruff for new PDF tests | Passed |
| TypeScript | Passed |
| Production frontend build | Passed |
| Production dependency audit | 0 vulnerabilities |
| Database migration head | a4190c190004 |
| Historical report integrity | Passed |
| Git whitespace validation | Passed |

Targeted tests overlap with broader regression suites.
Counts are not aggregated as unique tests.

## Live External Ingestion

Live DOI ingestion succeeded using DOI 10.21105/joss.03021.
The imported paper contained four pages with source anchors.

Live arXiv ingestion succeeded using 1706.03762v7.
The imported paper contained fifteen pages with source anchors.

Duplicate imports returned the existing paper identity.
Missing full-text links and invalid PDF inputs were handled
through controlled API responses.

Detailed evidence is recorded in
week7_ingestion_corrective_verification.md.

## Frontend Integration

General Study supports questions without an uploaded paper,
controlled errors, cancellation and retry.

Folder import is exposed in the workspace, with bounded
monitoring and incomplete-submission handling.

DOI and arXiv lookup, full-text availability checks,
remote import and duplicate reporting are exposed through
the workspace.

Remote imports do not replace the active PDF reader document,
preventing mismatches between displayed text and paper identity.

## Dataset Integrity

The Week 7 handoff verification passed.

SHA-256:
8e64f9661e9c17497f46289b0144333c9386be0f99aec3622e19fdf547bd0f10

- Development PDFs: 10
- Development reference questions: 10
- Development model cases executed on v2: 0
- Reported held-out papers: 10
- Reported held-out cases: 50
- Answerable held-out cases: 40
- Unanswerable held-out cases: 10
- Combined reference and reported cases: 60
- Combined distinct question formulations: 51
- Dataset release approval: pending

Dataset integrity verification does not constitute release
approval or a new model-quality evaluation.

## Conditional Skips

The final backend regression contained seven conditional skips:

- One PostgreSQL restoration integration test, independently
  verified during Shot 4A.
- One live Ollama concept evaluation requiring the local model.
- Five real-paper evaluation tests requiring external fixtures.

Live Qwen evaluation remains assigned to Rana and Rama.

## Known Limitations

- Original PDF binaries are not persisted for remote reader loading.
- OCR is not implemented for scanned image-only documents.
- Full live folder-import browser verification remains outstanding.
- Browser API integration tests use synthetic responses.
- Stopping folder monitoring does not cancel backend jobs.
- Individual polling requests lack a dedicated client-side timeout.
- WebKit was not verified in the local environment.
- An initial Firefox launch terminated with SIGKILL.
  The independent retry and full regression passed.
  The original termination cause was not established.
- FastAPI emitted one OpenTelemetry deprecation warning.
- Dataset source permissions and release approval require
  the relevant owners' confirmation.
- Shared frontend changes require teammate review.

## Reproduction

Use an isolated PostgreSQL 17 and Redis 7 environment.

From services/api:

    python -m alembic upgrade head
    python -m pytest tests -q -rs --tb=short
    python -m ruff check tests/test_pdf_edge_cases.py

From the repository root:

    python -m scripts.week7_handoff verify
    python -m pytest tests/week7/test_week7_handoff.py -q

From apps/frontend:

    npm ci
    npm run lint
    npm test
    npx tsc --noEmit
    npm run build
    CI=1 npx playwright test --project=chromium --workers=1
    CI=1 npx playwright test --project=firefox --workers=1
    npm audit --omit=dev

The final backend regression used disposable database and
Redis containers. Existing application containers were preserved.

## Conclusion

The agreed corrective implementation and local regression
scope is complete. No failures remain in the executed final
regression suites.

This does not constitute unrestricted production readiness,
completion of unexecuted model evaluations, dataset release
approval or final PR acceptance.

Remaining architectural limitations are explicitly documented.
