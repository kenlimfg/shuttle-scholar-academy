# P04 students and resources verification

P04 adds owner-only management of students/contact details, class types, venues, courts, coaches, and recurring class defaults. Student billing preferences and regular-class selections persist across restarts. Archiving retains records, optimistic versions prevent stale overwrites, and database foreign keys enforce business ownership.

Rates use integer minor units. Unset rates remain distinct from zero. Class types specify per-student or whole-lesson fees and per-lesson or hourly units. No new business rates are assumed or seeded. Dated planning, attendance, charges, and resource reservations belong to later tasks.

## Checks

- Windows verification uses Python 3.14.6, Node 24.15.0, and Microsoft Edge for desktop/mobile Playwright layouts. Test databases are isolated from the default application-data directory.
- Backend Ruff lint/format and mypy passed; **89 backend tests passed**. Coverage includes all six collections, input validation, role/business isolation, stale/concurrent updates, retained memberships, archive dependencies, and restoration.
- Migration checks create the actual P02 schema, retain an existing account and lesson across two upgrades, and verify catalog/membership persistence after application restart.
- Prettier, application/spec TypeScript, and Playwright/tool TypeScript checks passed. **46 frontend tests passed**, including conflict drafts, unset/zero money, retained inactive memberships, superseded list requests, and failed-list retry.
- The Angular production build passed. **19 browser tests passed** on desktop/mobile layouts, covering all six catalog collections, stale-edit recovery, archive dependencies, unset/zero rates, account permissions, and production assets. Total application tests: **154**.
- [Application CI](https://github.com/kenlimfg/shuttle-scholar-academy/actions/runs/46151033371) passed at `f7e9c0b`. [Native package CI](https://github.com/kenlimfg/shuttle-scholar-academy/actions/runs/46151033489) passed on Windows x64, Mac ARM64, and Mac x64, including 15 desktop tests per platform, production/native builds, and frozen smoke checks. [PR #5](https://github.com/kenlimfg/shuttle-scholar-academy/pull/5) merged as `71f2fba`. P03's manual macOS acceptance and P12/P13 lifecycle checks remain open.

## Review comments and dispositions

| Kind | Finding | Resolution |
| --- | --- | --- |
| Concurrency defect | Membership-only updates could rely on the timestamp changing to advance the student version. | Increment the parent version explicitly in the transaction. A fixed-clock regression verifies stale updates cannot overwrite memberships. |
| Error handling defect | Dependency conflicts could be mistaken for stale edits and lock the form. | Return distinct conflict codes; only stale versions require reloading. API, component, and browser coverage checks the distinction. |
| Validation defect | Unicode digits could pass the recurring-time pattern but could not round-trip through the browser time input. | Require ASCII digits; both non-ASCII digit positions are covered by passing API tests. |
| Response-order defect | Rapid inactive-filter changes could display an older response after a newer one. | Cancel the previous list request. The controlled-response regression and final browser suite passed. |
| Error-state defect | New student could open an inaccessible editor after list loading failed. | Require a ready list before opening the form. The failed-load/retry regression and final browser suite passed. |
| Browser-test race | The coach sign-in test navigated before owner sign-out completed. | Wait for the sign-in heading before navigation. All 19 browser tests passed after the final fixes. |

The browser server now uses port 18765, separate from the native launcher's default 8765, with a fresh test dataset per run. The final review recheck found no unresolved required findings. Remote CI is checked separately before merging.
