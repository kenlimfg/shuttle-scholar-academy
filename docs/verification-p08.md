# P08 charges and receipts verification

P08 adds owner-managed bills, immutable original-booking charges, receipts, and allocations. Monthly and after-lesson preferences apply to recurring bookings, with explicit booking-level overrides before charging. Payment and attendance remain independent. See the [billing contract](billing.md).

## Checks

- Verified on Windows with Python 3.14.6, Node 24.15.0, and Microsoft Edge using isolated fictional records.
- Ruff lint/format and strict mypy passed. **193 backend tests passed**, including 16 new billing/migration cases. Coverage includes $65 x four lessons, planning exclusions/closures, immutable fee/currency snapshots, monthly and after-lesson preferences, booking overrides, partial allocations, cross-business/role/CSRF checks, stale and concurrent writes, duplicate keys, zero-balance settlement retries after later additions, paid moves, and restart persistence.
- A populated P07 database upgrades to `0006_charges_and_receipts` while preserving its plan, roster, fees, and linked move history. Upgrading creates no financial records automatically. Reinitialization leaves the saved state intact.
- Prettier, TypeScript tool checks, Angular compilation and the production build passed. **109 frontend tests passed**, including navigation protection, deferred-load errors, currency grouping, payment keys on HTTP LAN origins, partial-allocation validation, lost-response/session-expiry recovery, delayed initial reads, browser storage failure, and invalid recovery entries. Billing loads on demand; the initial bundle is **486.68 kB**, below the unchanged 500 kB warning budget.
- **39 browser tests passed** across desktop and 390-pixel phone layouts. New journeys verify a $260 monthly bill, a $100 receipt allocated as $65 plus $35, settlement of the remaining $160, a one-booking billing override, payment of only one after-lesson bill, attendance independence, and recovery of a committed payment after a lost response and browser reload. Horizontal overflow checks pass; desktop and phone screenshots were inspected.
- Desktop lint/format and strict typing passed. **15 desktop lifecycle tests passed**. A fresh Windows frozen package passed frontend assets, authentication/CSRF, planning, resources, attendance, a move into an excluded date, a free trial, duplicate-free charge generation, partial receipts, settlement retries, persistence after restart, and shutdown.
- Total: **341 application tests plus 15 desktop tests**. Browser fixture isolation was corrected after unrelated recurring classes with unset fees correctly blocked atomic charge generation. The complete browser suite then passed. After the final payment-recovery ordering fix, all 109 frontend tests and all 7 billing browser/setup checks passed again against the rebuilt production assets. Sandbox temporary-directory/process restrictions were handled by approved runs outside the sandbox.

Remote CI and native macOS packages were not rerun as part of these local results. Manual macOS acceptance and P12/P13 recovery/lifecycle acceptance remain open. No new physical-phone check or live-data import was performed. Receipt reversals, credit reconciliation, and reporting remain P09/P10 work.

## Review

| Kind | Finding | Resolution and verification |
| --- | --- | --- |
| Phone payment defect | `crypto.randomUUID()` is unavailable on the supported HTTP LAN origin. | Fixed: generate request keys using `crypto.getRandomValues()`. Component submission test passes with `randomUUID` unavailable. |
| Currency display defect | Aggregating balances and labelling booking fees with one currency could misrepresent retained currency snapshots. | Fixed: group outstanding totals by currency and expose each booking's original fee currency. Backend snapshot and frontend currency-grouping tests pass. |
| Payment retry defect | Clearing a pending key after an expired-session retry could lose the identity of an earlier committed partial payment. | Fixed: retain attempts through authentication/transient failures. Component tests recover the identical partial request after session expiry/remount; browser tests recover a committed settlement after a lost response/reload with exactly one receipt. |
| Recovery response ordering defect | Retrying a restored payment before its initial bill read completed could discard the payment response or later show stale balances. | Fixed: disable and guard retry while loading. A delayed-read regression verifies the retained request and final balance; all frontend and affected browser tests pass. |
| Recovery defect | An invalid browser recovery entry could prevent the billing workspace from loading or accepting payments indefinitely. | Fixed: validate stored attempts and expose an explicit recovery action after inspecting saved receipts. Storage and component tests pass. |
| Test fixture defect | Unrelated recurring classes with unset fees entered a billing test's draft and correctly prevented charge generation. | Fixed: exclude unrelated participants in each billing scenario's own draft without changing shared recurring defaults. All 39 browser tests pass. |

The review-code skill was applied during implementation and to the completed changes. Independent backend and frontend reviews, documentation/package review, and inspection of the final changes found no remaining behavior defects, required readability changes, or coding-preference findings. Session review comments record the substantive fixes above.
