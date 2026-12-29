# Week 2 Paper Study Corrective Verification

## Scope

GitHub issue: #10

Corrective implementation of the paper-grounded study interface,
PDF selection integration, response validation and browser coverage.

This report covers Shot 2 of the Weeks 1-2 corrective work.
It does not claim completion of all Week 2 acceptance requirements.

## Implemented functionality

- Paper-grounded question answering.
- Full-paper summaries.
- Section-specific summaries.
- Jargon and terminology explanations.
- Background explanations with separate paper evidence and
  general knowledge.
- PDF selection transfer with page context.
- Input validation and Unicode-aware length limits.
- Citation metadata display and cross-paper citation rejection.
- Request cancellation, retry and server error reporting.
- Paper-specific study state isolation.

## Verification

| Check | Result |
| --- | --- |
| Targeted study API unit tests | 22 passed |
| Full frontend unit regression | 83 passed |
| Targeted Chromium browser tests | 11 passed |
| Targeted Firefox browser tests | 11 passed |
| Full Chromium browser regression | 31 passed |
| Full Firefox browser regression | 31 passed |
| ESLint | Passed |
| TypeScript | Passed |
| Production build | Passed |
| Production dependency audit | 0 reported vulnerabilities |
| Git diff validation | Passed |

The final regression comprised 145 successful test executions:
83 unit tests and 62 browser tests.

Targeted test results overlap with the full regression and are
not added to the final regression total.

## Browser acceptance

Both Chromium and Firefox verified:

1. Study operations require an uploaded paper.
2. Paper-grounded question answering.
3. Full-paper summaries.
4. Section summaries.
5. Terminology explanations.
6. Background explanations.
7. API failure handling and retry.
8. Cross-paper citation rejection.
9. Cancellation and stale response prevention.
10. Paper replacement and study state isolation.
11. PDF text selection and page context transfer.

The final browser regression ran in production mode with
one worker and automatic retries disabled.

## Development-mode investigation

The initial development-mode browser run passed one test and
failed ten tests at their shared PDF upload setup.

The production-mode retry passed without modifying the
application source. Both complete production-mode browser
suites subsequently passed.

The exact development-mode initialization failure was not
conclusively established.

## Limitations and remaining work

- Browser tests use a synthetic PDF and intercepted API responses.
- Live model inference and answer quality were not evaluated.
- Client cancellation does not establish server-side cancellation.
- Interactive citation navigation remains pending.
- Saving and reopening jargon entries remains pending.
- Real database persistence and document reopening require
  separate acceptance verification.
- WebKit was not verified locally.
- Populated-workspace accessibility requires additional coverage.

These limitations must remain visible in the final corrective
implementation report.

No backend model installation, database reset or deployment
configuration change was required for this shot.
