# P07 attendance and moves verification

P07 adds owner-managed attendance, trial/ad hoc participation, and linked one-date moves between confirmed lessons. Original planning selections and fee agreements remain identifiable. Attendance does not record payment or create credit. See the [attendance contract](attendance.md).

## Checks

- Verified on Windows with Python 3.14.6, Node 24.15.0, and Microsoft Edge using isolated fictional records.
- Ruff lint/format and strict mypy passed. **177 backend tests passed**, including attendance corrections, explicit trial zero/invalid fees, additions without enrolment changes, excluded-date reinstatement, cross-month movement chains, original fee/currency/duration snapshots, concurrent writes, stale source/destination guards, role/business isolation, CSRF, database uniqueness, and restart persistence.
- Populated P05/P06 draft and confirmed schemas upgrade with their selections, identities, and pricing preserved. Reinitialization leaves those snapshots intact. The existing persistence test now expects migration `0005_attendance_and_moves`.
- Prettier, TypeScript tool checks, Angular compilation and the production build passed. **89 frontend tests passed**, including failed/stale saves, explicit trial fees, moved-source and note-only corrections, canceled destination requests, navigation protection, confirmed planning headcounts, and deferred-load failure recovery. The attendance workspace loads on demand; the final initial bundle is **476.84 kB**, below the unchanged 500 kB warning budget.
- **33 browser tests passed** across desktop and phone layouts. New journeys cover the seventh student and resource shortfalls, a free trial, attendance corrections/reload, cross-month moves into excluded dates, retained source history and note correction, stale edits, and unsaved navigation guards. Actual initial lesson selection and horizontal page overflow are checked.
- Desktop lint/format and strict typing passed. **15 desktop lifecycle tests passed**. A fresh Windows frozen package passed assets, authentication/CSRF, timezone planning, resources, attendance, an excluded-date move, explicit free trial pricing, persistence after restart, and clean shutdown with an isolated runtime environment.
- Visual inspection of desktop and phone screenshots confirmed readable move forms, attendance cards, resource figures, and linked history. Total: **299 application tests plus 15 desktop tests**.

The complete verification workflow exposed an outdated migration-head expectation and a browser assertion that compared live resource suggestions during a concurrent catalog-rate edit. Both were corrected; the affected checks and all browser tests subsequently passed. Final frontend changes were verified by the full frontend suite and production build. Sandbox-only temporary-directory/process restrictions were handled by approved runs outside the sandbox.

P07 remote CI is separate from these local results. Native macOS builds were not rerun locally; manual macOS acceptance and P12/P13 recovery/lifecycle acceptance remain open. No new physical-phone check or live student import was performed.

## Review

| Kind | Finding | Resolution and verification |
| --- | --- | --- |
| Concurrency defect | Building a mutation response after commit could mix an old roster version/count with a second writer's participant data. | Build the complete response before commit. A regression inserts a second write immediately after commit and proves the first response remains internally consistent. |
| Headcount defect | New planned participants had no in-memory booking status before ORM defaults were applied, so a pre-flush count could report zero. | Explicitly initialize Booked status; initial-generation, rebuild, and capacity tests pass. |
| Correction defect | Moved-source records hid their note and attendance correction controls. | Preserve note visibility and allow absent/unmarked corrections while rejecting Present or a second source move. Component and desktop/mobile browser tests pass. |
| Usability defect | Editing an attendance note required an unrelated status toggle. | Add an explicit edit action initialized from saved status/note; note-only correction tests pass. |
| Load recovery defect | A failed deferred component download could leave Attendance blank before its API error handler existed. | Add a host-connection/reload error message; the App regression verifies that navigation still works. |
| Verification defect | Resource browser tests compared changing catalog suggestions as though they were saved lesson allocations. | Compare all saved lesson, version, capacity, assignment, override, and cost state; retain live suggestions outside the persistence comparison. All 33 browser tests pass. |
| Coding preferences and build budget | Keep domain comparisons typed and the initial bundle within the existing warning threshold. | Use the existing resource-kind enum and load Attendance on demand. Type checks, frontend tests, and the production build pass. |

The review-code skill was applied during implementation and to the completed changes, with independent backend/frontend review and inspection of the package check and documentation. Session review comments record the fixes. No behavior defects, required readability changes, or coding-preference findings remain open.
