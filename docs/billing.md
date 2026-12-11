# Charges and receipts

Owners can open **Billing** from a lesson or from **More tools** to review bookings, generate charges, and record receipts. Regular lessons require a confirmed plan. Published one-date lessons can be billed without confirming unrelated regular classes. Planning exclusions, closed dates, and unpublished regular lessons do not create charges. Attendance remains independent: an absence does not cancel a charge or create a credit, and payment does not mark a student present.

## Preparing bills

New regular bookings start with the usual dates selected but **Awaiting reply**. Generating charges skips those bookings until the student’s dates are confirmed. If any included student in a shared-fee group is awaiting a reply, the whole split waits so early charges do not lock in an incorrect share. Pre-upgrade confirmed plans keep their eligibility. Adding a one-date booking is an explicit booking, not a reply on behalf of the student's regular class.

Regular bookings retain the student's billing preference from monthly planning. Trial and ad hoc bookings retain the preference agreed when they were added. Monthly billing groups one student's charges in the original month and currency; after-lesson billing gives each original booking its own bill. A booking-level override changes only that booking's billing arrangement before charges are generated.

Charges use saved fee amounts, charging units, currency, and duration. Hourly fees use integer minor units with half-up rounding. Changing a catalog rate or student preference does not rewrite existing bookings or charges. An explicit zero is a free lesson; an unset fee needs an explicit price before charging.

A moved booking is charged once against its original booking and original month, including when its replacement falls in a later month. The replacement does not create a second charge. The original charge and receipt history remain linked through [missed-lesson reconciliation](missed-lessons.md).

Generating charges again retains existing identities, amounts, and receipts. Later eligible per-student additions can receive new charges. Saved charges are immutable; a changed catalog rate or court arrangement does not silently reprice them.

Whole-lesson fees are divided equally among the original eligible participants with shared-fee snapshots, including those moved away. Incoming replacements and separately priced trials/additions do not join this split. Any remaining minor units are assigned in stable participant-ID order so the shares sum to the exact total. The optional court-cost setting adds only confirmed court costs to those shared fees; proposals never count as a booked charge. A one-hour pair at $100 with a confirmed $40 court therefore produces two $70 balances. Finalize shared participants and known court prices before generating these charges. Later additions to an already charged shared lesson require an explicit per-student fee.

## Recording payment

If a student has an available paid lesson carried from an earlier month, their later bill shows it separately from the amount owed. Opening the carryover shows the balance after applying it; **Apply credit to this bill** is an explicit deduction, never an automatic payment. It does not consume the credit merely by displaying it. A separate makeup remains possible until one of the two benefits has been used.

The **Paid** checkbox records a receipt for the bill's outstanding balance. For a monthly student this settles the combined monthly bill; for an after-lesson student it settles only that lesson. A zero balance needs no receipt. A balance cleared by a waiver or credit is labelled separately from a cash payment. The checkbox cannot erase a saved receipt by being unchecked.

**Advanced** shows individual charges, receipts, allocations, amounts received, and remaining balances. Record a partial amount, with an optional note, and allocate it to outstanding charges. All received money must be allocated to that bill; overpayments and allocations exceeding a charge balance are rejected. Cross-student receipts and unapplied cash are outside P08.

Each receipt submission has a unique request key. Retrying the same request returns the current bill with the original receipt retained, without recording another receipt or settling later additions. Reusing that key with different details fails. Bill versions guard simultaneous edits by two operators. If a response is lost, retry the retained request before starting another payment.

## Boundaries

[Missed-lesson reconciliation](missed-lessons.md) implements paid-absence approvals, linked makeups, later bill deductions, unpaid cancellation waivers, and explicit decision reversals. Bills and charges expose cash received, waived amounts, and credited amounts separately. The outstanding balance is the original charge less cash allocations, active waivers, and applied credits; recording attendance alone never approves an adjustment.

[Lesson and period figures](lesson-figures.md) implement attributable income, expenses, and monthly reports. Cash refunds and receipt reversal remain deferred, along with custom partial-credit policies. The [coach review](coach-review.md) still records provisional billing and private-pair policies.

## API

Paths are relative to `/api/v1`. All billing routes require an owner session scoped to its business; writes also require CSRF. Stale versions use `409` with `code: stale_version`, other business-rule conflicts use `code: conflict`, and invalid bodies return `422`.

| Method/path | Body | Result |
| --- | --- | --- |
| GET `/billing?month=YYYY-MM` | None | Eligible original bookings, price issues, bills, charges, receipts, and allocations. |
| POST `/billing/{month}/generate` | `{include_court_costs: boolean}` | Generate missing charges atomically and return the month's billing view. |
| PUT `/participants/{id}/billing` | `{version, billing_frequency, fee_amount_minor?}` | Override an uncharged original booking's billing arrangement. A null fee preserves the saved price. |
| POST `/bills/{id}/settle` | `{request_key, version}` | Settle the outstanding bill balance and return the bill. |
| POST `/bills/{id}/receipts` | `{request_key, version, amount_minor, note?, allocations?}` | Record a partial or full receipt; omitted allocations apply in charge order. |

Explicit allocations contain `{charge_id, amount_minor}` entries whose sum must equal the receipt amount. A charge can occur only once in an allocation request and must belong to the selected bill. Receipt request keys are unique within the business. Retrying a saved request is checked before its stale version, allowing a lost response to be recovered safely.

See the [attendance contract](attendance.md), [monthly planning contract](monthly-planning.md), and [implementation plan](implementation-plan.md).
