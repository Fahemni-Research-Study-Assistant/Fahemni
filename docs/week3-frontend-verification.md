# Week 3 frontend verification — Issue #15

Original implementation: [PR #59](https://github.com/Fahemni-Research-Study-Assistant/Fahemni/pull/59).
This follow-up documents evidence navigation and the outstanding collection UI acceptance checks.

## Setup

Use a development/test database and test papers. Do not delete the existing
PostgreSQL or Redis volumes. Copy `.env.example` to `.env` only if it does not
already exist; configure `POSTGRES_PASSWORD` and the local Ollama service/model
according to the repository README and extraction API guide. Do not commit secrets.

From the repository root:

```sh
docker compose up -d --build postgres redis api worker
docker compose exec -T api alembic upgrade head
docker compose ps
```

Ensure Ollama is available to the worker and that port 3000 is free (stop any
Compose frontend if using the local development server). In another terminal:

```sh
cd apps/frontend
npm ci
npx next typegen
npx tsc --noEmit
npm run lint
npm test
npm run build
npm run dev
```

Open `http://localhost:3000/collections`. Use browser DevTools Network to record
requests and responses, with any sensitive data redacted. The frontend uses the
`/backend` proxy; its default local API is `http://localhost:8000`.

## Acceptance checks

| Check | Procedure | Expected result | Live status |
| --- | --- | --- | --- |
| Collection membership | Create a collection, add/remove PDFs, reload. | Correct membership persists. | Retest pending |
| Field validation | Try zero, nine, duplicate or blank fields; then use 1–8 valid fields. | Invalid input is rejected; valid batch is accepted. | Retest pending |
| Extraction progress | Start a batch with valid papers and a blank PDF fixture; inspect job states. | Progress updates; failure is isolated to the affected paper. | Previously reported; retest pending |
| Retry | Record job IDs/states; click Retry failed papers. | Finished jobs are not reset or processed again. | Previously reported; retest pending |
| Source navigation | Choose a result with populated evidence; click Evidence, then Open source page N. Compare the displayed paper ID (Network request), page, passage ID and text against `GET /papers/{paper_id}`. | The cited stored page and passage appear inline, with surrounding page context; quote match is shown. | Pending |
| Invalid source | In a controlled test/mock, return 404, wrong paper, wrong page, missing passage or a nonmatching quote. | Clear error or warning; no substitution or false match. | Pending browser verification |
| Source network failure | With the app open and evidence available, stop the test API (`docker compose stop api`), open source page, then start the API and click Retry source page. | An error appears, followed by correct source data after retry. | Pending |
| Poll recovery | During a test batch, stop the API briefly, then start it (`docker compose start api`). | Polling error appears; progress recovers without a new batch. | Pending |
| Uncertain create | With a controlled proxy/mock, allow POST batch creation but drop the response; retry using Retry same batch request. Compare request keys and persisted batch IDs. | Same request key and batch; no duplicate batch. | Pending; requires controlled response-loss simulation |
| Dispatch failure | On a disposable test stack, stop Redis before dispatch (or mock the `/run` failure); keep the saved batch ID, restore Redis and click Run / resume batch. | Existing batch is resumed instead of recreated. | Pending |
| Editing conflict | Open the same field in two tabs; save tab A, then save the old version in tab B. | HTTP 409 shown; stale edit cannot overwrite new data. | Pending |
| CSV | Export after a correction; compare values, statuses and evidence with the table. | Correct escaped CSV with safe formula-like cells. | Retest pending |

Stopping/restarting services above is for a local disposable test environment only.
Restore all services after failure tests. Do not use `docker compose down -v`.

## API contracts

- `GET /papers/{paper_id}`: returns metadata and stored passages with page numbers,
  passage IDs and text. The evidence viewer checks the paper, page and passage IDs
  and compares the quote after whitespace normalization.
- `POST /collections/{collection_id}/batches`: creates a persistent batch using a
  request key and requested fields; `POST .../batches/{batch_id}/run` dispatches it.
- `GET .../batches/{batch_id}` and `GET /collections/{collection_id}/extractions`:
  provide progress and results; `POST .../batches/{batch_id}/retry-failed` retries failed jobs.
- `PUT /extractions/{extraction_id}/fields/{field_record_id}`: submits corrections
  with `expected_version`; stale versions return HTTP 409.

See [batch extraction](api/batch-extraction.md), [extraction worker](api/extraction-worker.md)
and [Week 3 persistence](api/week3-persistence.md) for backend details.

## Automated checks and limitations

`apps/frontend/tests/collections-verification.test.mjs` tests the source resolver,
missing/mismatched evidence, API/network errors, field validation, uncertain-request
classification, HTTP 409 details and CSV escaping using mocked fetch responses.
These are helper tests, not browser, database or live model tests. Run `npm test`
and record the result in the follow-up PR. The table above deliberately leaves
unexecuted live checks pending; update it with dated evidence after running them.

The stored-paper endpoint exposes extracted text, not the original PDF bytes.
Source navigation opens the stored text of the exact cited page and highlights
its cited passage, not the original PDF layout. A matching quote verifies text
presence, not whether the extraction's scientific conclusion is correct.
Original-PDF deep linking would require a separate retrieval/storage mechanism.

Record the commit, environment, actual outcomes, screenshots/response evidence
and any remaining failures in the follow-up PR before requesting issue closure.

## Final Verification Results — December 24, 2026

### Automated validation

- Frontend tests: 25 passed, 0 failed, 0 skipped.
- All eight new collection verification tests passed.
- All seventeen existing regression tests passed.
- TypeScript validation passed.
- ESLint validation passed.
- Next.js production build completed successfully.

### Manual verification

| Scenario | Result |
|---|---|
| Single-page source navigation | PASS |
| Multi-page source navigation | PASS |
| Evidence quotation matching | PASS |
| Correct paper, page and passage identification | PASS |
| Evidence API failure handling | PASS |
| Evidence retry after API recovery | PASS |
| Collection failure handling and recovery | PASS |
| Interrupted extraction job redispatch | PASS |
| Expired job lease recovery and renewal | PASS |
| Controlled two-page PDF extraction | PASS |

### Multi-page verification fixture

- File: `week3-multipage-verification.pdf`
- Total pages: 2
- Extraction field: `conclusion`
- Expected evidence page: 2
- Actual evidence page: 2
- Finished jobs: 1
- Failed jobs: 0
- Extracted conclusion: The proposed model improves classification performance.
- Evidence quotation validation: Successful.

### Known limitations

- The source viewer displays stored extracted text rather than the original PDF layout.
- Ollama encountered a Vulkan GPU device failure during testing. CPU-only inference restored model functionality.
- The interrupted large-paper extraction was successfully redispatched, but its final completion was not verified.
- Live HTTP 409 conflict handling and duplicate-request protection were not independently verified manually; these behaviors are covered by automated tests.

### Conclusion

The automated frontend checks and targeted manual evidence navigation scenarios passed. The implementation is ready for peer review.