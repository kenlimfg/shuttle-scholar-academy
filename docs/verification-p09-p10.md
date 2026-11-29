# P09/P10 reconciliation and figures verification

P09 implements explicit missed-lesson approval, makeup or carried credit consumption, unpaid cancellations, and auditable reversals. P10 adds lesson/day/month estimates and manual lesson or monthly expenses. See the [reconciliation contract](missed-lessons.md) and [figures contract](lesson-figures.md).

## Completed checks

Verified on Windows on 29 November 2026 with Python 3.14.6, Node 24.15.0, and Microsoft Edge using isolated fictional records.

- Ruff lint/format and strict mypy passed. **221 backend tests passed**, including paid/unpaid absences, partial-payment rejection, prior moves, makeup versus credit concurrency, stale payment approval, credit splitting, reversal history, restart persistence, permissions, CSRF, and business isolation. Reports cover credit and makeup attribution, receipt-timezone boundaries, currencies, resource snapshots, unknown overrides, closed lessons, and expense idempotency/version conflicts.
- Migration checks preserve populated P08 data through P09 and P09 data through P10 without creating entitlements or expenses automatically. The current migration head is `0008_lesson_figures`.
- Prettier, tools TypeScript checks, Angular tests and the production build passed. **124 frontend tests passed**. Tests cover draft retention, captured bill/entitlement versions, lost expense-response retries, cleared month input, incomplete prices, separate currency totals, adjusted-balance labels, and decision-form focus. Both new workspaces load on demand; the initial production bundle is **495.63 kB**, within the unchanged 500 kB warning budget.
- **45 browser tests passed** across desktop and 390-pixel mobile layouts. New journeys use a paid absence for a makeup, block duplicate consumption, reverse/reapprove it, apply a later credit, cancel and restore an unpaid charge, retain a stale draft, and record/edit/reverse expenses while keeping lesson and monthly totals distinct. Horizontal overflow checks pass. Desktop reconciliation screenshots were inspected; the long mobile reports also pass their layout assertions.
- Desktop lint/format and strict typing passed; **15 desktop lifecycle tests passed**. A fresh Windows frozen package passed existing application checks plus paid absence approval/reversal, expense creation/retry, report reads, unauthorized access checks, and persistence of decisions, expenses, and figures after restart. Shutdown passed.
- Total: **390 application tests plus 15 desktop tests**. Test temporary directories and build workers required approved execution outside the Windows sandbox. An initial reporting browser helper targeted the outgoing billing month input before the deferred view appeared; waiting for the Figures heading fixed synchronization and the full browser suite then passed.

Remote CI/native macOS package results are separate from these local checks. Manual macOS acceptance, new physical-phone validation, P11 calendar integration, and P12/P13 backup/lifecycle acceptance remain open. Cash refunds, receipt reversals, and partially paid cancellation policy are not claimed as implemented. Makeup reversal is unavailable after a further move; the demo retains that history rather than erasing it.

## Review

The review-code skill was applied during implementation and before commit. Backend and frontend work received independent review, including cross-review of reconciliation/reporting interactions and the package/documentation changes.

| Kind | Finding | Resolution and verification |
| --- | --- | --- |
| Payment concurrency defect | Another operator could settle an unpaid candidate after it was loaded and silently change cancellation into paid-credit approval. | Fixed: approval captures and checks the bill version as well as the roster version. Concurrent unpaid/partial payment regressions pass. |
| Reporting defect | An explicit unknown resource override fell back to an earlier known rate. | Fixed: override presence determines the rate; reports show incomplete profit. The same pre-existing billing court-pass-through defect was corrected and covered by a regression. |
| Reporting defect | Retained proposals on closed/inactive lessons could reintroduce those lessons into figures. | Fixed: inputs include only active, open lessons in confirmed plans. Closed-proposal regression passes. |
| Reporting defect | Using the viewed month's timezone could shift a receipt across month boundaries after timezone defaults changed. | Fixed: receipt attribution uses its original bill plan's timezone snapshot. Boundary regression passes. |
| UI defect | Clearing the month left the previous month writable while the visible selection was blank. | Fixed: restore the selected value on invalid input. Clear-month regression passes. |
| UI defect | A credit or waiver clearing a balance could be labelled as a cash payment. | Fixed: show adjustments and adjusted settlement separately from receipts; billing component and browser checks pass. |
| Accessibility | Opening a decision below the form could hide which student/lesson was being edited, especially on a phone. | Fixed: identify the selected booking and focus the decision form. Focus regression and browser journeys pass. |
| Verification defects | Reporting browser navigation could target the previous view; retry months reused confirmed fixtures; the package approval setup omitted the required attendance note. | Fixed: wait for the unique heading, isolate retry periods, and supply the note. All browser tests and frozen smoke pass. |

No required behavior or readability findings remain open. Coding preferences are applied: explicit TypeScript types, named standalone functions, object interfaces, domain enums, and helpers owned by their feature classes. Session review comments record the substantive findings and their fixes.
