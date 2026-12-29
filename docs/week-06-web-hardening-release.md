# Week 6 - Web Hardening and Release Candidate

## Overview

Issue #30 delivers frontend accessibility improvements, keyboard navigation,
responsive layouts, cross-browser verification, automated smoke testing,
and release-candidate deployment validation.

## Implementation

- Added accessible skip-to-content navigation.
- Improved keyboard focus visibility and sequential focus order.
- Improved accessible labels, landmarks, and navigation semantics.
- Improved reduced-motion support.
- Verified responsive layouts at desktop, tablet, and mobile widths.
- Added Playwright browser tests and automated axe accessibility checks.
- Resolved WebKit keyboard navigation compatibility issues.
- Updated frontend dependencies to address reported vulnerabilities.
- Integrated browser verification into GitHub Actions.

## Verification Results

| Check | Result |
| --- | --- |
| Frontend unit tests | 60/60 passed |
| Chromium | 14/14 passed |
| Firefox | 14/14 passed |
| WebKit | 14/14 passed |
| Total automated tests | 102/102 passed |
| TypeScript | Passed |
| ESLint | Passed |
| Production build | Passed |
| Automated accessibility scans | Passed |
| Manual keyboard navigation | Passed |
| Manual responsive verification | Passed |
| Dependency audit | Zero vulnerabilities at verification |
| Deployment configuration | Valid |
| API readiness | HTTP 200 |
| Frontend-proxied API readiness | HTTP 200 |
| Collections endpoint | HTTP 200 |
| PostgreSQL connectivity | Passed |
| Redis connectivity | Passed |

Responsive verification covered 1440x900, 768x1024,
390x844, and 320x568 viewports.

## Frontend Verification Procedure

From apps/frontend:

    npm ci
    npx playwright install chromium firefox webkit
    npm test
    npx next typegen
    npx tsc --noEmit
    npm run lint
    npm audit
    npm run build

Start the production frontend:

    npm run start -- --port 3200

In a separate PowerShell terminal:

    $env:PLAYWRIGHT_BASE_URL = "http://localhost:3200"
    npx playwright test

## Deployment Runbook

From the repository root, configure the required environment variables
using the existing project configuration templates.

Validate the deployment configuration:

    docker compose -f compose.yaml -f compose.deployment.yaml config --quiet

Build and start the deployment:

    docker compose -f compose.yaml -f compose.deployment.yaml up -d --build --wait

Apply database migrations:

    docker compose -f compose.yaml -f compose.deployment.yaml exec -T api alembic upgrade head

Check service status:

    docker compose -f compose.yaml -f compose.deployment.yaml ps

Verify the deployed frontend and proxied API:

    curl.exe --fail http://localhost:3000/
    curl.exe --fail http://localhost:3000/workspace
    curl.exe --fail http://localhost:3000/collections
    curl.exe --fail http://localhost:3000/backend/health
    curl.exe --fail http://localhost:3000/backend/ready
    curl.exe --fail http://localhost:3000/backend/collections

The deployment override restricts frontend access to localhost and
removes published ports for internal backend services.

## API Contracts

The frontend uses the /backend proxy for backend requests.

API_INTERNAL_URL configures the upstream API address.
The local default is http://localhost:8000.

- GET /health: API liveness.
- GET /ready: PostgreSQL and Redis readiness.
- GET /collections: Retrieve collections.
- POST /collections: Create a collection.
- POST /papers: Paper creation endpoint.
- GET /papers/{paper_id}: Retrieve a specific paper.

GET /papers is unsupported and correctly returns HTTP 405.

## CI Integration

The frontend CI job installs browser dependencies and executes
Playwright against the production build across all three engines.

Failed browser tests retain diagnostic screenshots and traces
as GitHub Actions artifacts for seven days.

The existing backend, ML, extraction, and Docker integration
jobs remain intact.

## Troubleshooting

- If readiness returns HTTP 404, verify that the API container
  was built from the current repository revision.
- If readiness returns HTTP 500 or connection errors during startup,
  inspect container status and API logs.
- Initial ML dependency imports can substantially delay API startup.
- Low Docker storage availability may slow image unpacking.
- Use a free frontend port if EADDRINUSE occurs.
- Avoid deleting persistent database volumes during troubleshooting.

Useful commands:

    docker compose ps
    docker compose logs --tail=100 api
    docker compose exec -T redis redis-cli ping
    docker compose exec -T postgres pg_isready -U fahemni -d fahemni

## Known Limitations

- Automated browser tests use simulated API responses.
- Live smoke verification was performed using the updated local
  production frontend and the rebuilt Docker API.
- Full containerized release verification remains subject to CI.
- Playwright WebKit coverage does not replace native Safari testing.
- Automated accessibility scans do not establish complete WCAG compliance.
- API cold startup and Docker image unpacking were slow in the
  local Windows environment, but readiness eventually passed.
- The deployment configuration is intended for local restricted access,
  not an independently hardened public production environment.

## Release Acceptance

Local frontend verification and live API smoke checks passed.
Final acceptance requires passing GitHub CI and reviewer approval.

Only source, configuration, documentation, and sanitized test
fixtures are included in the release candidate.


## Final integration hardening

- Corrected the tracking reference to Issue #30.
- Hardened the skip link using a clipped, keyboard-focusable
  presentation with immediate visibility on focus.
- Added viewport and clipping assertions to the keyboard
  navigation regression tests.
- CI browser tests launch the actual Next.js standalone
  production server, including static and public assets.
- Browser tests retain all Chromium, Firefox and WebKit
  projects, with no disabled accessibility rules or retries.
- Local WebKit verification requires a supported operating
  system or matching Playwright container. A container
  download failure is an environment limitation, not a
  successful browser test.
