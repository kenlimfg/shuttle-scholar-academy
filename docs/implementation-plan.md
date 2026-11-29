# Proof of concept implementation plan

The first demonstration must let the coach prepare a month, accommodate a late signup, move a student's lesson, record attendance and payments, and inspect the resulting figures from a computer and phone on the same network. It uses sample records. See the [requirements](requirements.md) and [architecture](architecture.md) for the baseline; the [coach review](coach-review.md) owns provisional policies.

Task checkboxes record implementation progress. Milestone acceptance remains pending until all of its tasks and platform checks are complete.

## Delivery conventions

Keep one repository, clear feature boundaries, and explicit presentation, workflow, business-rule, and persistence layers. Use descriptive names and focused functions. Comments explain decisions that the code cannot express clearly. Documentation covers setup, architecture, and operational procedures concisely.

Each task includes its relevant automated tests. Business tests exercise observable rules; database/API tests cover persistence, transactions, and permissions; browser tests cover important user journeys on desktop and phone layouts. Formatting, static checks, and tests must pass before a task is marked complete. Add installation and recovery checks as packaging becomes available.

Pin compatible, supported tool versions during P01. The coach's installation must not require a development environment. Avoid adding infrastructure for later subscription features during the local POC.

## Milestone 1 Local application foundation

- [x] **P01 Establish the application structure.** Set up Angular 22 and FastAPI, feature boundaries, development commands, automated checks, and a build that serves the compiled frontend through the backend. Start with one sample lesson displayed through the API. Completed 28 November 2026; see [verification](verification-p01.md).
- [x] **P02 Persist records and introduce local accounts.** Add SQLite migrations, explicit business ownership, local user sessions, permission checks, and isolated sample data. Verify persistence after restart and that unauthenticated clients cannot access business records. Completed 28 November 2026 with 46 backend, 23 frontend, and 13 browser tests passing. See [verification and review status](verification-p02-p03.md).
- [x] **P03 Prove packaged local operation.** Create a minimal launcher and separate Windows/macOS builds with the required runtime bundled. Provide start, open, status, stop, and the current phone-access address. Verify computer-to-phone access on a trusted LAN and ensure stopping the launcher leaves no unintended server running. Native builds, frozen-package smoke, and 15 desktop tests passed on Windows x64 and both Mac architectures. The user confirmed Windows launcher and physical-phone checks on 28 November 2026. Manual macOS acceptance remains open under the platform exception below; milestone/platform lifecycle acceptance is not complete. See [verification](verification-p02-p03.md#p03-native-packaging-checks).

Acceptance: a packaged build displays the same saved sample lesson on the host and a phone, survives restart, and does not require Python, Node, or Docker on the host. Verify both operating systems independently. If macOS build/test access is unavailable, keep its acceptance open while other work progresses; do not describe it as verified.

## Milestone 2 Monthly planning and attendance

- [x] **P04 Manage students and resources.** Implement student/contact details, configurable class types and fee units, recurring class slots, venues/courts, coaches, and rate settings. Owner-only management, archive/restore, version conflicts, and retained regular-class memberships are verified with 89 backend, 46 frontend, and 19 browser tests. See [verification and review](verification-p04.md).
- [x] **P05 Prepare a monthly draft.** Expand weekly enrolments into dated lessons and per-student date selections. Apply student exclusions and whole-class closures. Rebuilding an unchanged draft must not duplicate lessons, participants, or charges. Protect already recorded attendance and financial history from silent regeneration. Implemented stable identities/exclusions and confirmation that freezes planning snapshots; later attendance/billing workflows act on confirmed records. Planning itself creates no charges or attendance. Verified with 119 backend, 62 frontend, 23 browser, and 15 desktop tests plus Windows frozen smoke. See [verification and review](verification-p05.md).
- [x] **P06 Handle capacity and resource changes.** Allow several courts/coaches per lesson. Show capacity and overlapping-booking warnings, proposed additional resources, confirmation status, and the cost impact of proposed changes. Suggestions use recorded information and require manual booking/availability confirmation. Implemented owner-only resource planning with lesson capacity/rate overrides, retained snapshots, stale-edit protection, and reconfirmation after timetable changes. Verified with 158 backend, 75 frontend, 27 browser, and 15 desktop tests plus Windows frozen smoke. See [verification and review](verification-p06.md).
- [x] **P07 Record attendance and moves.** Support trials, ad-hoc participation, one-date rescheduling, and attendance separate from payment. Keep the source of a moved or missed lesson so later makeup/credit processing can act on it once. Implemented confirmed-lesson rosters, explicit trial fees, excluded-date reinstatement, linked moves preserving original fee/currency/duration, attendance corrections, and concurrency guards. Verified with 177 backend, 89 frontend, 33 browser, and 15 desktop tests plus Windows frozen smoke. See [verification and review](verification-p07.md).

Acceptance: generate a month with a final-week closure, uncheck one student's date without changing their weekly enrolment, then add a seventh student to a sample lesson configured for six. Show the resource shortfall and costs without presenting an unconfirmed court as booked. Changing attendance must not change payment status implicitly.

## Milestone 3 Charges credits and lesson figures

- [x] **P08 Calculate charges and record receipts.** Honor each student's monthly or after-lesson billing preference, including recurring enrolments, with booking-level overrides. Generate charges from included dates and snapshotted fees. A paid checkbox records settlement of the applicable bill or charge. Advanced controls expose amounts received, allocations, partial payments, and balances. Repeated submissions must not record the same payment twice. Implemented immutable original-booking charges, explicit shared-fee/court splits, monthly/per-lesson bills, receipt allocations, and durable retry protection. Verified with 193 backend, 109 frontend, 39 browser, and 15 desktop tests plus Windows frozen smoke. See [verification and review](verification-p08.md).
- [ ] **P09 Reconcile missed lessons.** Implement the provisional makeup/credit policy with explicit records linking the original entitlement to its replacement or later deduction. Test paid and unpaid cancellations, makeup consumption, carried-forward credits, correction/reversal, and concurrent edits. A makeup and a next-month deduction must not both consume the same entitlement.
- [ ] **P10 Calculate lesson and period figures.** Assign booked court and coaching costs to lessons, support manual expenses, and show lesson/day estimates plus monthly general expenses. Keep attributable lesson income, cash received, outstanding fees, and unused credits distinct. Preserve past fee/cost snapshots when defaults change.

Acceptance examples use unchanged sample rates: four adult lessons at $65 total $260. After payment and one approved missed lesson without a makeup, one credit reduces the next four-lesson month's new amount due to $195. Taking a makeup instead leaves no additional credit. Cancelling an unpaid charge must not manufacture paid credit. A one-hour private pair at $100 plus a $40 court totals $140, provisionally split into two $70 balances.

For a recurring student who pays after each lesson, recording one payment must settle only that lesson's balance. The credited missed lesson and its eventual replacement must not both contribute the same income to lesson totals. General monthly expenses must not be silently spread across days or lessons.

## Milestone 4 Demonstration and installation readiness

- [ ] **P11 Finish the calendar and phone workflows.** Show monthly lesson counts, times, headcounts, and lesson/day figures. Provide readable access to lesson details on small screens. Verify adding a student, moving a lesson, marking attendance, and recording a payment in browser tests.
- [ ] **P12 Verify backup restore and upgrade.** Provide a consistent backup/export and tested restore process. Keep business data outside the installed program. Test upgrading with existing records and recovery from a failed migration. Store backup copies separately from the host's sole data copy.
- [ ] **P13 Verify platform lifecycle.** Test clean installation, first launch, relaunch, phone access, shutdown, upgrade, and uninstall on Windows and macOS. Remove only application-owned startup/network integration. Uninstall must offer an explicit data-retention or deletion choice. Record platform/CPU coverage and signing limitations.
- [ ] **P14 Prepare the coach demonstration.** Seed clearly fictional students and reproducible scenarios, run the complete monthly story, and collect answers to the coach review in one discussion. Record any changed policies before a live pilot.

Acceptance: all demonstrated calculations reconcile, sample data remains separate from any future live dataset, and packaging/recovery checks have recorded results on both platforms. No live student import is implied by completing the demonstration.

## Subsequent phases

After feedback, validate policies and prepare a deliberate live-data setup with access and backup arrangements suitable for real records. Managed hosting can then add HTTPS, Google sign-in, and a tested SQLite-to-PostgreSQL transfer. Verify roles and business isolation before offering the application to other coaching businesses. Self-service signup, subscription collection, and external court/messaging/payment integrations are later scope.
