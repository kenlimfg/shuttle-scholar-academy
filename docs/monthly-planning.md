# Monthly planning

P05 implements the draft/review/confirm workflow in the [requirements](requirements.md). It uses current regular-class and student defaults; it does not reconstruct historical enrolments. P07 adds a separate [Attendance workspace](attendance.md) for confirmed lessons. P08 provides [charges and receipts](billing.md) from the original confirmed bookings.

## Behaviour

Open **Plan [month]** beside the displayed calendar month. A draft resumes through **Continue planning**; publishing never creates bills.

1. **Prepare draft** creates dated lessons from current regular classes and student enrolments.
2. Expand a class, **Students**, and a student's name to review their dates. Changes to expected dates autosave; **Confirm listed dates** records that student's reply. **Skip [month]** excludes the student's open dates in this class for this month only. A preselected student is expected, not automatically confirmed, billed or present.
3. Under **Lesson dates**, record the courts confirmed by the venue or skip one class on one date. Neither action changes the student's reply. Skipping one class does not skip other classes on the same day. **Undo** in a draft restores that date with its saved courts and coaches. If a rebuild changes its time or venue, or the month is confirmed while it is skipped, those bookings need reconfirmation.
4. **Confirm [month]** publishes the reviewed lessons to the calendar. For an outstanding late reply, the coach can untick unavailable dates and **Confirm listed dates** together. Already billed, attended, moved, or otherwise handled bookings cannot be silently changed. Other students’ bookings and payments stay intact. The plan shows available carried lessons separately from scheduled dates. **Prepare bills** in [Billing](billing.md) applies eligible carryovers; confirming the plan does not.

**Rebuild from current defaults** refreshes an unconfirmed draft when regular classes, enrolments, or other defaults change, including class fees, capacities, and student billing preferences. It returns you to the review step; it does not publish the month. Review newly generated dates and students, save changes, check resources, then confirm. Last-minute additions after confirmation belong in the calendar's **Add student** flow and do not require rebuilding the month.

Prepare a selected month to expand active weekly classes into dated lessons, with active enrolled students included by default. Review individual student dates and close/reopen class dates, including a date range within the month. Closures affect currently generated lessons; review new occurrences after rebuilding from changed defaults.

Student inclusion is stored independently from closure and source activity. Reopening a class does not reselect an excluded student. Rebuilding reconciles stable lesson and participant identities, retains exclusions, and deactivates removed sources without deleting them. Confirming prevents rebuilding from current defaults. The schedule shows confirmed, active, open lessons, plus existing lessons outside monthly plans.

**Re-open plan** saves corrections separately. The published month stays available for attendance, payments and calendar work until the owner confirms the corrections. Discarding the revision leaves published records alone. Reconfirming updates only the edited selections, replies, lesson closures and courts; it does not recreate lessons, change paid or otherwise handled bookings, or replace dated one-off lessons. If another operator records an incompatible change, the whole confirmation is rejected instead of applying some edits.

Snapshot times, names, venue, class pricing inputs/capacities, currency/timezone, and student billing preference. Unset rates and venues stay unset. P05 does not calculate charges, record attendance, or issue credits. Later workflows must preserve the confirmed history and operate through explicit lesson/booking changes.

## API contract

All endpoints use `/api/v1/monthly-plans/{YYYY-MM}`, require an owner session, and scope records to that session's business. Writes require CSRF. Unknown plans return 404; stale versions return 409 with `code: stale_version`; other state conflicts use `code: conflict`. Validate whole batches before writing.

| Method/path suffix | Body | Behaviour |
| --- | --- | --- |
| GET | None | Read a plan. |
| POST `/generate` | `{version: null}` or `{version: number}` | Null creates once, or returns the existing plan without rebuilding. A version explicitly rebuilds a draft from current defaults. |
| PUT `/selections` | `{version, selections: [{lesson_id, student_id, included}]}` | Change individual date selections atomically. |
| PUT `/replies` | `{version, recurring_slot_id, student_id, confirmed, include_all?, expected_lesson_ids?}` | Record one class member’s monthly reply (including after publication). In drafts, optionally set all open dates together. For late replies to a published plan, optionally list the exact expected lesson IDs; only untouched, unbilled dates may change. |
| POST `/lessons` | `{request_id, local_date, title, start_time, duration_minutes, class_type_id, venue_id, student_ids, coach_ids?}` | Publish one dated lesson only. A repeated identical request returns the same lesson; it does not change recurring enrolments or publish other lessons. |
| PUT `/closures` | `{version, start_date, end_date, recurring_slot_id: string or null, closed, keep_assignments?}` | Close/reopen matching generated lessons. Null slot means all classes. Only a single date and named class can use `keep_assignments: true` for Skip/Undo in a draft. |
| PUT `/lessons/{lesson_id}/courts` | `{version, court_ids, new_court_numbers?}` | Set a draft occurrence’s booked courts or stage them in an open revision. New numbers are saved in the venue catalog without a rate; discarding a revision discards its booking changes, not the catalog entries. |
| POST `/reopen` | `{version}` | Start an editable revision of a confirmed plan. |
| POST `/discard-revision` | `{version}` | Discard staged corrections without changing the calendar. |
| POST `/confirm` | `{version}` | Publish a fresh plan or atomically apply an open revision. No charge creation. |

Responses return the complete plan: `id`, `month`, `version`, `status` (`draft`/`confirmed`), `is_revision`, `business_timezone`, `currency`, `created_at`, `updated_at`, and `lessons` sorted by start time and ID. An open revision is returned as a draft to planning clients; other workflows continue to read the published lesson and participant records.

Each lesson includes `id`, `title`, `recurring_slot_id`, `local_date`, `starts_at`, `ends_at`, nullable `venue_name`, `class_type_name`, nullable `fee_amount_minor`, `fee_unit`, `fee_scope`, nullable `players_per_court`/`players_per_coach`, `source_active`, `is_closed`, effective `participant_count`, and `participants`.

Each participant includes `id`, `student_id`, `student_name`, `billing_frequency`, `source_active`, saved `included`, and derived `effective_included`. Effective inclusion also requires an active, open lesson and active participant source. The response retains inactive occurrences for review, while the normal planning view focuses on active occurrences.

The monthly plan owns the aggregate version. Database uniqueness covers business/month, business/source-slot/local-date, and business/lesson/student. Business-scoped composite foreign keys protect references. Existing lessons remain outside regeneration; stable lesson IDs support resource assignments and future attendance/billing records.

Resource saves also advance the monthly plan version, and planning changes advance lesson resource versions. Rebuilds retain assignments and rate snapshots unless the time, venue or source changes. A skipped draft lesson is excluded from overlap checks; **Undo skip** retains its assignments. Advanced date-range closures and publishing a final skip reset confirmations. Publishing never confirms a proposal. See the [resource contract](lesson-resources.md).

P07 preserves the saved planning selections while applying one-date operational additions and moves. A moved-out participant remains in the original lesson with `effective_included: false`; an unused excluded target can become operationally included without changing its saved `included` flag. Confirmed lesson headcounts reflect the current roster. Attendance itself does not remove a booking or mark it paid. Roster changes advance the affected plan and resource versions.

Calendar expansion uses `zoneinfo` and pinned [tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/). The native bundle includes that database on both platforms, following [Python's cross-platform guidance](https://docs.python.org/3/library/zoneinfo.html#data-sources). The frozen smoke forces package-based timezone lookup and verifies a Monday 19:00 Singapore lesson becomes 11:00 UTC.
