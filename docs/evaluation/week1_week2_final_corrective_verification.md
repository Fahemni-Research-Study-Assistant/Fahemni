# Week 1 and Week 2 Final Corrective Verification

Date: 2026-12-29

## Scope

Corrective frontend work associated with issues #5 and #10.

The implementation preserves the existing application architecture,
approved visual theme, backend contracts and model configuration.

## Week 1 corrections

- Integrated the themed shadcn UI foundation.
- Added reusable shared UI controls.
- Preserved responsive layouts and keyboard navigation.
- Verified production compilation and automated accessibility checks.

## Week 2 corrections

- Integrated paper-grounded questions and answers.
- Integrated full-paper and section summaries.
- Integrated jargon explanations and background knowledge.
- Connected PDF text selection to paper study operations.
- Preserved citation metadata and model identity.
- Added citation inspection and PDF page navigation.
- Added source-linked jargon saving and retrieval.
- Rejected cross-paper citations and stale responses.
- Preserved cancellation, retry and error handling.
- Verified saved study recovery and paper isolation.

## Final automated verification

| Verification | Result |
|---|---|
| Frontend unit tests | 83 passed |
| Chromium | 32 passed |
| Firefox initial full run | 31 passed, 1 infrastructure error |
| Firefox targeted cancellation repeat | 5 passed |
| Backend regression | 796 passed, 7 skipped |
| ESLint | Passed |
| TypeScript | Passed |
| Production build | Passed |
| Production dependency audit | 0 vulnerabilities |
| PostgreSQL migrations | Passed |
| Git whitespace validation | Passed |

Final verification produced 947 successful test executions,
including repeated Firefox cancellation tests.

All 147 frontend test scenarios across the unit and browser
suites passed either initially or during targeted verification.

## Persistence acceptance

A disposable PostgreSQL database was migrated to revision
a4190c190004.

A PDF was uploaded through the actual API, and a note and
source-linked jargon record were saved.

After restarting PostgreSQL and starting a new API process,
the identical PDF was uploaded again.

The following were verified:

- Stable paper identity.
- Duplicate detection.
- Recovery of the original note without modification.
- Recovery of the original jargon and evidence.
- Isolation of saved records between different papers.

The temporary database was removed after verification.

## Verification incidents

The initial persistence experiment reused its database for
subsequent regression tests. Two tests expecting a first-time
PDF upload received a duplicate result.

The final regression used a fresh database with zero stored
papers. All 796 executed backend tests passed.

One Firefox cancellation test initially encountered a Playwright
connection/object lifecycle error. The test passed five
consecutive targeted executions without application code changes.
The precise underlying Playwright error was not independently
established.

The backend emitted one OpenTelemetry deprecation warning.

## Limitations

- Browser acceptance tests use synthetic API responses.
- Real persistence was independently verified against PostgreSQL.
- Live Qwen inference was not repeated on this workstation.
- Local WebKit and native Safari verification were not performed.
- Reopening uses identical PDF re-upload and stable paper identity.
  Direct server-side reopening of the original PDF binary was not
  implemented.
- The seven skipped backend tests remain outside the passing count.
- Existing repository licensing decisions remain unchanged.
- Automated accessibility results do not constitute a complete
  manual accessibility certification.

## Conclusion

The corrective implementation passed the executed frontend,
backend and persistence verification after resolving the test
environment incidents described above.

No confirmed application regression remains from these runs.
The documented limitations remain applicable.
