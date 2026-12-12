# Attendance

Open a published lesson from **Calendar** to take attendance, or use **More tools → Attendance** for booking notes and corrections. Regular lessons become available when the month is confirmed; one-date lessons are available immediately. Draft regular lessons, closed dates, inactive occurrences, and legacy lessons with only a headcount have no editable roster here.

## Participation and attendance

To record a voluntary change already agreed with a student, open their name on the upcoming lesson’s calendar roster, choose **Move student**, and select a replacement in the appropriate month. Opening the options does not release their original place; saving transfers the booking without a second charge. There is no invitation to track in the app.

For a whole-class change, **Lesson options → Reschedule lesson** or **Cancel lesson** previews the outcome for each booking. Students unavailable on a replacement date can be excluded individually. The original lesson remains in the history, eligible paid cancellations receive one carryover, and unbilled cancellations do not create new fees. A change with an unresolved payment or attendance conflict cannot be partly applied.

From **Calendar**, choose a date and open a lesson to see its student list without leaving the day. **Present** and **Absent** save immediately; **Undo** restores only the marks made by the last successful action in that roster view. **All Present** changes only unmarked, expected students and preserves recorded absences. Concurrent updates require reloading instead of overwriting another operator's changes.

**Can't attend** records advance notice rather than silently marking the student absent. First offer a remaining lesson in the same business-local week; the replacement picker excludes conflicting bookings and retains the original charge. If there is no replacement, a fully paid eligible booking can carry one credit forward. Other bookings can be recorded as **Not coming** without adjusting a bill. Notice releases the booked place and removes the student from **All Present**. **Undo notice** restores the place and reverses an unused rollover; a credit already applied to a bill must be reviewed in **Missed lessons**.

For an untouched regular booking still **Awaiting reply**, **Can't attend** opens the selected month's planning screen instead: exclude the unavailable date before billing. For dates already agreed, recording notice alone releases a place but does not waive the agreed fee.

Choose an existing student and add a booking for one lesson. **Ad hoc** and **Trial** are the initial choices; owners can add more types in **Settings → Participation types**. The calendar's **Add student** flow also lets you register a new student inline, with billing after each lesson and no recurring enrolment. Full student/contact records are managed in **Settings → Students**. An unused excluded date can be reinstated this way without changing its original planning selection. These additions do not change the student's regular-class memberships. Ad hoc bookings use the lesson's saved fee unless an explicit per-student, per-lesson amount is entered. Trials require an explicit amount; zero means a free trial. The booking retains its fee and billing-preference snapshots for later billing.

Each custom participation type uses either the lesson-fee rule or an explicit-fee rule. Its rule is fixed after creation; create another type to use a different rule. Renaming requires acknowledging that the new label will appear on all existing bookings and attendance history using that type. Saved fees, payments, attendance, and enrolments remain unchanged. Custom types can be deactivated to remove them from new additions while retaining their labels on past records; the three default types remain active. Moves retain the selected type.

In the calendar roster, **Present** and **Absent** save immediately. **All Present** marks only unmarked, expected students; **Undo** reverts only the marks saved by that action. The full Attendance workspace still offers **Not recorded** and **Save attendance** for manual corrections and notes. The count above the roster shows how many booked students still need a saved mark. Use **Edit note** to change a note without changing the attendance mark. Corrections update the attendance record while retaining the booking's identity. An absence keeps the booking and its source; it does not remove a reserved place, approve a credit, or settle a payment. No charges, receipts, or credit balances are created by this workspace. P08 provides a separate [billing workspace](billing.md); missed-lesson reconciliation belongs to P09.

## Moving a booking

Open the student's **Booking details → Move student**, then choose a destination month and a confirmed lesson. Review its time, class, and available resource information to decide whether it is suitable. The application does not verify ability grouping, external availability, or court bookings.

A move changes only this student's dated booking. The original row remains visible as moved, and the replacement links to both its immediate predecessor and the original booking. Further moves retain the same origin. A booking already marked present must be corrected before it can move. Stale requests and a second move of the same source cannot create another replacement.

An unused excluded date can receive a move while retaining its original planning exclusion. A date already booked for this student, already used in a move, or carrying attendance history cannot receive another booking. Repeated moves cannot loop back into an already used row.

Moving preserves the original pricing agreement, currency, original duration, and billing preference. It does not independently grant a makeup credit or next-month deduction. P09 must reconcile against the shared original booking so one entitlement cannot fund both benefits.

## Shared-data behaviour

Roster changes update saved lesson headcounts and invalidate resource and monthly-plan versions. Resource requirements therefore reflect late additions and moves; existing manual resource confirmations are not replaced by an automatic booking. Attendance alone does not reduce the booked headcount.

Each write checks the current roster version, and moves also check the destination version. Writes are atomic and scoped to the signed-in owner's business, with CSRF protection. A stale editor retains unsaved input until **Discard and reload** is chosen. Regular class defaults, planning exclusions, and confirmed fee snapshots remain separate from attendance corrections.

## API contract

Paths below are relative to `/api/v1` and require an owner session. Unknown or other-business references return 404, unsupported states return 409 with `code: conflict`, and stale versions return 409 with `code: stale_version`. Writes require CSRF. Additions return 201; other successful operations return 200.

| Method/path | Body | Result |
| --- | --- | --- |
| GET `/attendance-lessons?month=YYYY-MM` | None | Confirmed, active, open planned lesson summaries in the requested local month. |
| GET `/lessons/{id}/attendance` | None | Lesson summary, roster `version`, participants, and linked booking history. |
| POST `/lessons/{id}/participants` | `{version, student_id, kind, participation_type_id?, fee_amount_minor?, billing_frequency?}` | Updated roster; kind is `trial` or `ad_hoc` and must match the active participation type. Omitting the type uses the default for that kind. A trial requires an explicit fee. |
| PUT `/participants/{id}/attendance` | `{version, attendance_status, attendance_note}` | Updated roster; status is `unmarked`, `present`, or `absent`. |
| GET `/participants/{id}/move-options?month=YYYY-MM` | None | Available lessons and their roster versions for an agreed move. |
| POST `/participants/{id}/move` | `{version, target_lesson_id, target_version, same_week?, target_month?}` | Returns updated source and target rosters. A requested week or month is rechecked before the move. |
| POST `/lessons/{id}/change-preview` | `{new_date, excluded_participant_ids}` | Returns a token, the per-student outcomes and any blockers without changing bookings. Use a null date and no exceptions for cancellation. |
| POST `/lessons/{id}/change` | Same as preview plus `token` | Applies the reviewed changes atomically; an identical retry returns the saved result. |

Participants expose the stable ID, student and billing snapshots, participation kind, `participation_type_id`, the current `participation_type_name`, attendance status/note, booking status (`booked`/`moved`), saved planning flags, `operational_added`, derived `effective_included`, and fee amount/unit/scope/currency/original duration. `root_participant_id`, `previous_participant_id`, and destination IDs preserve the movement chain. The history lists linked dated bookings with current participation names; it is not a receipt ledger or an audit of every attendance correction.

The owner catalog at `/participation-types` supports GET (with `include_inactive`), POST, and GET/PUT by ID. Inputs are `name`, `kind`, and `is_active`; updates require `version`. The `0009_participation_types` migration adds shared type definitions and booking associations, resolving existing bookings to their default kind without rewriting saved financial data. Existing businesses receive the three defaults during upgrade, and new businesses receive them on creation.

See the [implementation plan](implementation-plan.md), [monthly planning contract](monthly-planning.md), [resource contract](lesson-resources.md), and [coach policies to validate](coach-review.md).
