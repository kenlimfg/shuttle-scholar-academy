# P11 calendar and phone workflow verification

P11 adds a monthly calendar, phone agenda, lesson/day figures, and navigation into existing attendance, billing, student, and resource workflows. The [calendar contract](calendar.md) describes saved timezones, permissions, and financial boundaries. No database migration is required.

## Completed checks

Verified on Windows on 29 November 2026 with Python 3.14.6, Node 24.15.0, and Microsoft Edge using isolated fictional records.

- Backend Ruff lint/format and strict mypy passed. **239 backend tests passed**, including 18 new calendar cases covering authentication, business isolation, coach financial privacy, confirmed/open lesson selection, local-month boundaries, saved timezone changes, headcount updates, report consistency, mixed currencies, and unavailable legacy figures.
- Frontend formatting, tools TypeScript checks, and **138 frontend tests passed**. The 15 focused calendar tests passed again after correcting the cash/balance explanation. Navigation regressions cover a nonfirst lesson, a disappeared selection, pending-draft protection, coach restrictions, sign-out reset, and payment recovery taking precedence over a calendar month.
- Production build passed with an initial bundle of **497.23 kB**, within the unchanged 500 kB warning budget. The calendar remains loaded on demand.
- **51 browser tests passed** across desktop and 390-pixel phone layouts. The calendar journey creates a student, adds a one-date booking, records an absence, moves it, marks destination attendance, records payment, and checks updated headcounts and financial attribution. Coach privacy, empty months, retry behavior, business-month default, and returning to the saved month are verified. Horizontal-overflow assertions pass; desktop and phone calendar/detail screenshots were inspected.
- Desktop lint/format and strict typing passed; **15 desktop lifecycle tests passed**. A fresh Windows frozen package passed its complete smoke workflow, including calendar lesson counts, equality with reporting figures, unauthorized-read rejection, saved calendar data after restart, and shutdown.

Total: **428 application tests plus 15 desktop tests**.

Build workers, browser processes, and Python temporary-directory fixtures required execution outside the Windows sandbox. Remote CI and native macOS package results are separate from these local checks. Manual macOS acceptance, a fresh physical-phone run, and P12/P13 backup and lifecycle acceptance remain open.

## Review

The review-code skill was applied during implementation and final review. Backend, calendar UI, workflow integration, documentation, and the frozen-package check received independent review.

| Kind | Finding | Resolution and verification |
| --- | --- | --- |
| Behavior defect | Opening a later calendar lesson loaded its roster but the selector initially displayed the first lesson. | Fixed: bind selected options in attendance and resources, retain an explicit empty choice, and refuse to substitute another lesson when the requested one disappears. Navigation regressions pass. |
| Documentation defect | The day summary said outstanding fees followed bill dates. | Fixed: explain that balances follow original billed lesson dates; cash follows receipt dates. Traced against reporting logic; focused calendar tests pass. |
| Stale guidance | Attendance still described billing and credits as future work. | Updated to point to Billing and Missed lessons; attendance component checks pass. |
| Browser-test defects | Setup expected a December lesson in the current month; generic Month selectors raced workspace navigation; payment/account assertions ran before asynchronous saves completed; a moved charge assertion used the destination rather than its original lesson. | Updated setup month selection, waited for destination headings and completed requests, and retained the original-charge assertion while checking destination income. All 51 browser tests pass. |

No required behavior, readability, or author-preference findings remain open. Explicit TypeScript annotations, named standalone functions, object interfaces, domain enums, and feature-owned helpers follow the review-code preferences. The final staged snapshot was reviewed before commit.
