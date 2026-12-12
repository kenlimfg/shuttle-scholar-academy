# Lesson resources

P06 manages courts and coaches for dated lessons. It uses the saved participant count and capacity settings to show resource needs. It does not add attendance, student moves, charges, receipts, or profit calculations.

## Owner workflow

For a published lesson, open its date in **Calendar**. Select its court or teaching-coach row to record a confirmed arrangement, including when there is no shortage. These controls do not contact anyone or make a reservation. Only assigned teaching coaches count toward coverage. Substituting a coach changes just the selected lesson.

**Save courts** normally affects just this date. Expand **Also use these courts on other dates** only when the venue has confirmed the same courts for several occurrences. Review the current bookings beside each date and tick the ones to replace. Only open occurrences of the same regular class, venue, local start time and duration are eligible. A stale selection leaves the whole batch unapplied; reload to review the latest bookings. Other coaches, unselected proposals and existing rate overrides are not replaced.

Open **More tools → Monthly planning → Lesson resources**, select a month, and choose a lesson. **Arrange resources** beside a lesson in **Dates & students** opens that lesson directly; Calendar also offers a contextual resource action. Active, open draft and confirmed lessons can be managed. Prepare a monthly draft first when the required dates do not exist yet.

Review the players per court and per coach, then add the required courts and coaches as proposals. Suggestions use the application's recorded assignments; they do not check a venue's booking system or a coach's external calendar. Check availability and arrange the booking yourself before marking an assignment confirmed.

Capacity needs use the included player count. Proposed resources remain separate from recorded confirmations. A lesson with seven players and a limit of six per court needs two courts. The same calculation applies independently to coaching capacity. A missing capacity setting means the requirement is unknown. A blank lesson override uses the class snapshot.

Review overlapping assignments and the costs before saving. An overlap warning describes a local record, not external availability. Lessons that end exactly when another starts do not overlap. Both proposals and confirmed arrangements produce warnings. Confirmation is permitted despite an overlap; the warning remains visible and must be resolved manually.

Confirmation counts describe recorded decisions, not guaranteed capacity or availability. An archived resource retains its saved confirmation with an inactive warning. It cannot be newly assigned or confirmed; change it to a proposal or remove it before saving other changes. Courts must belong to the lesson's recorded venue when one is linked. Older lessons without a linked venue show court venue names for manual checking.

## Costs and saved arrangements

**Other court numbers** in Calendar or Monthly Planning accepts numbers not yet listed at this venue. A matching active numbered court is reused. A new court is saved with an unknown hourly rate; set its usual rate in Settings or override a dated arrangement if a price is known. In a reopened monthly plan, the number joins the venue list, but its assignment is not published until the draft is confirmed.

Court defaults are hourly; coaching defaults can be hourly or per lesson. A lesson-specific arrangement can override the amount and either charging unit. Rates are stored in integer minor units, and hourly estimates use the lesson duration with half-up rounding per resource. These are estimates for resource arrangements, not invoices or payments.

An unset rate means the cost is unknown. An explicit zero means no charge. Known subtotals and the number of unpriced arrangements are shown separately so an incomplete estimate cannot appear to be a complete zero-cost booking.

Saved arrangements retain their names and rate snapshots when catalog defaults change. **Use saved rate** removes a lesson-specific override without fetching a newer catalog rate. Changing a draft's time or venue turns its assignments back into proposals. **Skip lesson** removes a single draft occurrence from overlap checks but keeps its assignments for **Undo skip**. Advanced date-range closure, removing an occurrence, or publishing a skipped date resets its confirmations. An unchanged rebuild retains existing arrangements.

## Continuing the demonstration

To demonstrate a seventh player, add a fictional student to a confirmed lesson from Calendar. Reopen the lesson's resources to review its new court and coach requirements. For regular enrolment changes before confirmation, update the student's usual classes and rebuild the draft, then review resources. Late participants and moves update headcounts without automatically booking additional resources.

When a confirmed lesson is short of a court or coach, **Coach recommendation** distinguishes two questions: how many more players would fill the extra capacity, and how many trial fees would cover the extra cost. A visible confirmed lesson checks for updates every 15 seconds when there are no unsaved resource edits. The estimate uses proposed rates where available, or comparable rates already recorded for this lesson. It is not a booking or a payment. If a price is unknown or ambiguous, price the proposals first. Trial fee coverage is shown only when the roster and saved fees clearly identify the extra trial bookings.

For example, with six players per court and coach, going from 18 to 19 requires a fourth court and coach. There is room for five more players after confirmation. If the additions cost S$130 and the nineteenth player booked a S$50 trial, two more such trials would cover the remaining S$80. A second S$50 signup leaves four places to fill and only one more trial fee to cover the remaining S$30. Once a resource is confirmed, its cost moves out of this estimate; the recommendation is not a profit figure for the whole lesson. The prompts distinguish finding resources from confirming existing proposals; no action is performed automatically.

Capacity, coach coverage, actual rates, and minimum booking periods remain provisional policies in the [coach review](coach-review.md). Confirm them before a live pilot.

## API and editing boundaries

- `GET /api/v1/lesson-resources?month=YYYY-MM` lists the month's open lessons.
- `GET /api/v1/lessons/{lesson_id}/resources` returns the saved assignments, capacity assessment, candidates, overlaps, and estimated costs.
- `PUT /api/v1/lessons/{lesson_id}/resources` replaces the lesson's assignments and capacity overrides atomically using the returned version.
- `GET /api/v1/lessons/{lesson_id}/confirmed-resources?kind=court|coach` returns the calendar editor with eligible court-copy dates or the class’s previously assigned teachers.
- `PUT /api/v1/lessons/{lesson_id}/confirmed-resources` updates only the selected kind using `version`, `kind`, and `resource_ids`. For courts, `new_court_numbers` can register numbers at the lesson’s venue. Pass `other_dates: []` for a single lesson, or explicit `{lesson_id, version}` entries when copying booked courts. The complete change succeeds or fails together.

These endpoints require an owner account and use its business identity. Writes also require the session's CSRF token. Stale versions return the existing `stale_version` conflict code. The editor preserves unsaved changes until the owner saves, discards, or explicitly reloads the latest record.

Monthly planning and resource edits share concurrency protection so a resource save cannot silently overwrite a newer headcount or timetable. Confirmation of a monthly plan publishes its lesson dates; it does not confirm any proposed court or coach.
