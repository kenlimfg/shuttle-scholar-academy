# Monthly planning

P05 implements the draft/review/confirm workflow in the [requirements](requirements.md). It uses current regular-class and student defaults; it does not reconstruct historical enrolments. P07 adds a separate [Attendance workspace](attendance.md) for confirmed lessons. P08 provides [charges and receipts](billing.md) from the original confirmed bookings.

## Behaviour

Open **Plan [month]** beside the displayed calendar month. A draft resumes through **Continue planning**; publishing never creates bills.

1. **Prepare draft** creates dated lessons from current regular classes and student enrolments.
2. Expand a class and a student to review their dates. Changes to expected dates autosave; **Confirm listed dates** records that student's reply. **Skip [month]** excludes the student's open dates in this class for this month only. A preselected student is expected, not automatically confirmed, billed or present.
3. **Courts and coaches by date** opens assignments without changing any replies. Use **Lesson details and planning tools** for closures, archived occurrences or rebuilding.
4. **Confirm [month]** publishes the reviewed lessons to the calendar. For an outstanding late reply, the coach can untick unavailable dates and **Confirm listed dates** together. Already billed, attended, moved, or otherwise handled bookings cannot be silently changed. Other students’ bookings and payments stay intact. Generate charges separately in Billing; regular bookings awaiting replies are held. Available older paid entitlements appear separately, not as automatic deductions.

**Rebuild from current defaults** refreshes an unconfirmed draft when regular classes, enrolments, or other defaults change, including class fees, capacities, and student billing preferences. It returns you to the review step; it does not publish the month. Review newly generated dates and students, save changes, check resources, then confirm. Last-minute additions after confirmation belong in the calendar's **Add student** flow and do not require rebuilding the month.

Prepare a selected month to expand active weekly classes into dated lessons, with active enrolled students included by default. Review individual student dates and close/reopen class dates, including a date range within the month. Closures affect currently generated lessons; review new occurrences after rebuilding from changed defaults.

Student inclusion is stored independently from closure and source activity. Reopening a class does not reselect an excluded student. Rebuilding reconciles stable lesson and participant identities, retains exclusions, and deactivates removed sources without deleting them. Confirming freezes these snapshots against further draft rebuilding or edits. The schedule shows confirmed, active, open lessons, plus existing lessons outside monthly plans.

Snapshot times, names, venue, class pricing inputs/capacities, currency/timezone, and student billing preference. Unset rates and venues stay unset. P05 does not calculate charges, record attendance, or issue credits. Later workflows must preserve the confirmed history and operate through explicit lesson/booking changes.

## API contract

All endpoints use `/api/v1/monthly-plans/{YYYY-MM}`, require an owner session, and scope records to that session's business. Writes require CSRF. Unknown plans return 404; stale versions return 409 with `code: stale_version`; other state conflicts use `code: conflict`. Validate whole batches before writing.

| Method/path suffix | Body | Behaviour |
| --- | --- | --- |
| GET | None | Read a plan. |
| POST `/generate` | `{version: null}` or `{version: number}` | Null creates once, or returns the existing plan without rebuilding. A version explicitly rebuilds a draft from current defaults. |
| PUT `/selections` | `{version, selections: [{lesson_id, student_id, included}]}` | Change individual date selections atomically. |
| PUT `/replies` | `{version, recurring_slot_id, student_id, confirmed, include_all?, expected_lesson_ids?}` | Record one class member’s monthly reply (including after publication). In drafts, optionally set all open dates together. For late replies to a published plan, optionally list the exact expected lesson IDs; only untouched, unbilled dates may change. |
| POST `/lessons` | `{request_id, local_date, title, start_time, duration_minutes, class_type_id, venue_id, student_ids}` | Publish one dated lesson only. A repeated identical request returns the same lesson; it does not change recurring enrolments or publish other lessons. |
| PUT `/closures` | `{version, start_date, end_date, recurring_slot_id: string or null, closed}` | Close/reopen matching generated lessons within this month. Null slot means all classes. |
| POST `/confirm` | `{version}` | Freeze a reviewed draft. No charge creation. |

Responses return the complete plan: `id`, `month`, `version`, `status` (`draft`/`confirmed`), `business_timezone`, `currency`, `created_at`, `updated_at`, and `lessons` sorted by start time and ID.

Each lesson includes `id`, `title`, `recurring_slot_id`, `local_date`, `starts_at`, `ends_at`, nullable `venue_name`, `class_type_name`, nullable `fee_amount_minor`, `fee_unit`, `fee_scope`, nullable `players_per_court`/`players_per_coach`, `source_active`, `is_closed`, effective `participant_count`, and `participants`.

Each participant includes `id`, `student_id`, `student_name`, `billing_frequency`, `source_active`, saved `included`, and derived `effective_included`. Effective inclusion also requires an active, open lesson and active participant source. The response retains inactive occurrences for review, while the normal planning view focuses on active occurrences.

The monthly plan owns the aggregate version. Database uniqueness covers business/month, business/source-slot/local-date, and business/lesson/student. Business-scoped composite foreign keys protect references. Existing lessons remain outside regeneration; stable lesson IDs support resource assignments and future attendance/billing records.

P06 resource saves also advance the monthly plan version, and planning changes advance lesson resource versions. Rebuilds retain assignments and rate snapshots, but a time or venue change resets manual confirmations. Closing or removing a lesson resets confirmations and excludes it from overlap checks. Month confirmation never confirms proposed resources. See the [resource contract](lesson-resources.md).

P07 preserves the saved planning selections while applying one-date operational additions and moves. A moved-out participant remains in the original lesson with `effective_included: false`; an unused excluded target can become operationally included without changing its saved `included` flag. Confirmed lesson headcounts reflect the current roster. Attendance itself does not remove a booking or mark it paid. Roster changes advance the affected plan and resource versions.

Calendar expansion uses `zoneinfo` and pinned [tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/). The native bundle includes that database on both platforms, following [Python's cross-platform guidance](https://docs.python.org/3/library/zoneinfo.html#data-sources). The frozen smoke forces package-based timezone lookup and verifies a Monday 19:00 Singapore lesson becomes 11:00 UTC.
