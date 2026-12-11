# Lesson and period figures

P10 adds the owner-only **More tools → Figures** workspace. Select a month to inspect confirmed lessons, daily estimates, monthly totals, and manual expenses. Each currency has separate figures; the application does not convert or sum different currencies.

## What each figure means

| Figure | Meaning |
| --- | --- |
| Attributable lesson income | Saved charges, or estimates from saved booking fees before charge generation, assigned to the lesson providing the booking. |
| Cash received this month | Receipts recorded during this month, using each original bill's saved timezone for its receipt date. It is independent of the lesson date and credit usage. |
| Outstanding fees | Current unpaid balances on bills belonging to the selected month, after cash allocations, waivers, and credits. A moved booking retains its original bill month. |
| Unused credits | Current available entitlements across all months. This is not a historical month-end balance. |
| Confirmed resource costs | Saved court and coaching rates and explicit lesson overrides for confirmed arrangements. |
| Manual lesson expenses | Explicit expenses assigned to that lesson, including owner coaching time only when entered. |
| General monthly expenses | Costs such as shuttlecocks assigned to the month; never silently distributed to lessons or days. |
| Estimated profit | Attributable income less confirmed resource costs and manual expenses; the monthly figure also deducts general expenses. |

An ordinary move or makeup attributes the original charge once to its current replacement. An approved absence awaiting a credit, or consumed by a later deduction, contributes no income to the missed lesson. A later charged lesson retains its full fee as attributable income even when partly funded by a credit; that deduction records no new cash. Reversing the decision restores the corresponding original attribution.

The figures include only active, open lessons from confirmed monthly plans. Closed and inactive lessons stay excluded even if draft resource proposals remain attached. Proposed resources are shown separately and are not deducted from profit. Unknown confirmed rates or unpriced bookings make profit **Incomplete** instead of reporting a partial cost as the total. An explicit unknown override remains unknown even if an earlier saved rate exists. Zero is a known free amount.

Rates are snapshots. Editing resource or student defaults does not rewrite existing lesson arrangements or charges. Explicitly editing a lesson arrangement changes its current estimate. Before generating bills, shared lesson fees use the same equal-share and minor-unit rounding rules as billing; optional court pass-through is reflected in saved charges after generation.

## Manual expenses

Choose **Add expense**, enter a description and amount, and assign it to either the month or a confirmed lesson. General expenses use the business currency at creation; lesson expenses use the lesson plan's saved currency. Edit the description or amount with version protection. To change the month or lesson assignment, reverse the old expense and record a new one.

Reversed expenses remain visible but are excluded from costs. New expense submissions carry a request key; retrying the same request after a lost response cannot create another expense. Stale edits remain visible until explicit discard/reload. Expense amounts use integer minor units; more than two decimal places is rejected.

## API

All paths are relative to `/api/v1`; owner permissions, business isolation, CSRF, and standard stale-version conflicts apply.

| Method/path | Body | Result |
| --- | --- | --- |
| GET `/reports?month=YYYY-MM` | None | Per-currency totals, days, lessons and expense history. |
| POST `/expenses` | `{request_key, month, lesson_id?, description, amount_minor}` | Create one expense; the same request key returns that saved expense. |
| PUT `/expenses/{id}` | `{version, description, amount_minor}` | Update a current expense. |
| POST `/expenses/{id}/reverse` | `{version}` | Retain the expense as reversed and exclude its cost. |

Lesson rows can contain separate currencies when a moved booking retains an earlier currency. Match them by lesson ID and currency. Nullable profit fields indicate incomplete prices. Calendar integration remains P11; these are current operational estimates, not a closed accounting ledger. See [missed lessons](missed-lessons.md) and [coach policies](coach-review.md).
