# Missed-lesson reconciliation

P09 adds the owner-only **More tools → Missed lessons** workspace. Record attendance and generate the original charge before approving an absence. Approval is an explicit business decision; neither marking a student absent nor receiving payment creates a credit automatically.

## Approve and use an entitlement

For advance notice on an already-paid calendar booking, open the student's **Can't attend** action. Offer a replacement in the same business-local week first. If none works, **Carry over to next month** releases the reserved place and retains one paid benefit without marking a future lesson absent or modifying the original receipt. Preparing a later monthly bill applies the available carryover when the currency matches and the full deduction fits. Just opening a plan or viewing a bill does not use the carryover. Unpaid and partially paid bookings do not earn a rollover. An unused notice can be undone. Once its credit is used, reverse the financial decision rather than erasing the notice from the roster.

Select the absence month and review the original student, lesson, charge, and cash received. Approving a fully paid absence creates one entitlement for that original charge. An unpaid cancellation instead waives that charge's balance and creates no credit. A partially paid lesson must be settled before approval; the demo does not invent a partial-makeup or refund policy. Free lessons create no paid credit.

An available entitlement can be used once:

- **Makeup:** choose a later confirmed lesson, review suitability and resource capacity, then book it. The replacement uses the original booking's fee and move chain, and creates no second charge.
- **Later deduction:** select the same student's bill in a later month and the same currency. Its outstanding balance must cover the whole entitlement. The deduction can span several charges on that bill. It is a credit allocation, not another cash receipt.

The sample policy has no automatic expiry. Four paid $65 lessons with one approved absence leave a $65 entitlement; applying it to the next $260 bill leaves $195 due. Taking a makeup consumes that entitlement instead. Existing ordinary moves retain their original charge; an absent terminal replacement can be reconciled without issuing a benefit for the earlier moved-away booking.

The workspace lists absence candidates for the selected month and entitlement history across all months, so carried-forward credits remain visible. The approved missed booking stays marked absent. Active decisions block ordinary moves and attendance corrections that would bypass reconciliation.

## Corrections and simultaneous edits

Reverse a mistaken decision explicitly. Reversing a deduction deactivates its credit allocations and restores the later bill's balance; receipts remain unchanged. Reversing an unpaid cancellation restores the original debt. Reversing an unused approval removes the available credit. Reapprove the absence to make another decision.

Whole-class changes are different: the original lesson no longer runs. Its unpaid waiver or unused carryover cannot be reversed to restore the original place. Reversing a makeup or deduction used from that lesson makes the paid benefit available again; it does not reopen the cancelled lesson.

A makeup can be reversed while its replacement remains unmarked and has not moved again. Correct replacement attendance first if necessary. Makeup reversal is unavailable after another move; the application rejects changes that would silently erase that history. The source booking is restored and the replacement is excluded, retaining any original planning exclusion. Reconciliation events preserve the actor, note, replacement and bill links even after reversal.

Approvals check both roster and bill versions. Makeup and deduction writes also check the entitlement and destination versions. SQLite serializes the transaction; simultaneous makeup and credit requests cannot consume the same entitlement. Repeated or stale requests return a conflict rather than apply a second benefit. The UI retains failed drafts until **Discard and reload** or explicit discard. A charge already funded with a credit cannot generate another paid credit; reverse its incoming credit first.

## API

All paths below are relative to `/api/v1` and require an owner session in the record's business. Writes require CSRF. Stale versions return `409` with `code: stale_version`; other business conflicts return `409` with `code: conflict`.

| Method/path | Body | Result |
| --- | --- | --- |
| GET `/reconciliation?month=YYYY-MM` | None | Absence candidates and entitlement history. |
| POST `/participants/{id}/reconciliation` | `{version, bill_version, note?}` | Approve the paid absence or cancel the unpaid charge. |
| POST `/reconciliation/{id}/makeup` | `{version, target_lesson_id, target_version, note?}` | Consume the entitlement with a linked replacement. |
| POST `/reconciliation/{id}/apply-credit` | `{version, target_bill_id, bill_version, note?}` | Consume the entitlement against a later bill. |
| POST `/reconciliation/{id}/reverse` | `{version, note?}` | Reverse the decision and retain audit history. |

Billing responses expose `waived_minor` and `credited_minor` separately from receipts. Outstanding balance is the original charge less cash allocations, unpaid waivers, and applied credits. A balance cleared by an adjustment is labelled separately from a cash payment.

Cash refunds, receipt reversal, custom partial-credit policies, and rate-change policy validation remain outside this demonstration. See the provisional [coach policies](coach-review.md), [billing contract](billing.md), and [figures](lesson-figures.md).
