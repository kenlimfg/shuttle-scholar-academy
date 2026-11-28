# P01 verification

Verified locally on Windows on 28 November 2026 with Node 24.15.0, Python 3.14.6, Angular 22.3.0, and Microsoft Edge through Playwright. See [setup and commands](../README.md) and the [implementation plan](implementation-plan.md).

| Check | Result |
| --- | --- |
| Prettier formatting | Passed |
| TypeScript tools and strict Angular compilation | Passed |
| Ruff lint and formatting | Passed |
| Strict mypy | Passed across 10 Python files |
| Backend tests | 24 passed |
| Frontend unit tests | 6 passed |
| Production build | Passed; compiled Angular assets served by FastAPI |
| Browser tests | 6 passed across desktop and phone-sized viewports |
| Windows development-server shutdown | Started the reloader and worker, received a successful health response, triggered interrupt handling, and verified the port stopped accepting connections |

The browser suite loads the actual production application and API, verifies Singapore lesson times with the browser set to Los Angeles, checks JavaScript delivery and horizontal overflow, and exercises retry and empty states. Backend tests cover the response contract, lesson timestamp/count constraints, known frontend routes, missing builds/assets, unknown API routes, and traversal protection.

The local command was `npm run verify` with `PLAYWRIGHT_CHANNEL=msedge`. GitHub Actions is configured to run the same checks using bundled Chromium on Ubuntu; this local record does not claim a remote CI result.

One dependency warning remains: Starlette reports that its HTTPX-based test client is deprecated in favour of HTTPX2. All backend tests pass; a test-client dependency update can be handled separately.

## Review Code followup

The Review Code skill identified four coding-convention and readability findings. No new runtime defect was demonstrated in the reviewed P01 scope. All four findings were addressed and the resulting diff received a second review.

| Review comment | Change | Status |
| --- | --- | --- |
| Missing explicit TypeScript annotations and untyped response access | Added precise field, variable, function, signal, and view-model types. The browser test treats parsed JSON as unknown and compares it with a typed expected response before checking the UI. | Addressed |
| Repeated schedule-state strings | Added ScheduleStatus and used its members in the state union, transitions, and template comparisons without changing their values. | Addressed |
| Misleading requestLessons test helper | Renamed it to expectLessonsRequest with an explicit TestRequest return type; renamed the rendered-text helper for clarity. | Addressed |
| Arrow variables used for local JavaScript helper functions | Converted the shutdown helpers to named function declarations with descriptive names, preserving short callbacks and process-tree shutdown behaviour. | Addressed |

After these changes, all 36 automated tests, formatting/type checks, and the production build passed again. The focused Windows development-server shutdown check also passed. The second review found no new issues. The [project instructions](../AGENTS.md) now require this review, fix, verification, and user-reporting sequence before future commits.

P01 is a read-only sample-data foundation. No SQLite persistence, user accounts, editable scheduling, financial workflows, or end-user installers are delivered in this task. Phone-sized browser tests do not establish physical-phone LAN connectivity, and macOS packaging remains unverified until the corresponding platform tasks.
