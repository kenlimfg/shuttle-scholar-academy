# Attendance

P07 adds an owner workspace for the individual bookings in confirmed monthly lessons. Prepare and confirm a month first, then open **Attendance**. Drafts, closed dates, inactive occurrences, and the legacy sample lesson with only an aggregate headcount are outside this workspace.

## Participation and attendance

Choose an existing student and add a booking for one lesson. **Ad hoc** and **Trial** are the initial choices; owners can add more types in **Resources → Participation types**. Schedule's **Add student** flow also lets you register a new student inline, with billing after each lesson and no recurring enrolment. Full student/contact records are managed in **Resources → Students**. An unused excluded date can be reinstated this way without changing its original planning selection. These additions do not change the student's regular-class memberships. Ad hoc bookings use the lesson's saved fee unless an explicit per-student, per-lesson amount is entered. Trials require an explicit amount; zero means a free trial. The booking retains its fee and billing-preference snapshots for later billing.

Each custom participation type uses either the lesson-fee rule or an explicit-fee rule. Its rule is fixed after creation; create another type to use a different rule. Renaming requires acknowledging that the new label will appear on all existing bookings and attendance history using that type. Saved fees, payments, attendance, and enrolments remain unchanged. Custom types can be deactivated to remove them from new additions while retaining their labels on past records; the three default types remain active. Moves retain the selected type.

Record **Present**, **Absent**, or **Not recorded**, with an optional note. Corrections update the attendance record while retaining the booking's identity. An absence keeps the booking and its source; it does not remove a reserved place, approve a credit, or settle a payment. No charges, receipts, or credit balances are created by this workspace. P08 provides a separate [billing workspace](billing.md); missed-lesson reconciliation belongs to P09.

## Moving a booking

Choose a destination month and a confirmed lesson. Review its time, class, and available resource information to decide whether it is suitable. The application does not verify ability grouping, external availability, or court bookings.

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
| POST `/participants/{id}/move` | `{version, target_lesson_id, target_version}` | Atomically updated `source` and `target` rosters. |

Participants expose the stable ID, student and billing snapshots, participation kind, `participation_type_id`, the current `participation_type_name`, attendance status/note, booking status (`booked`/`moved`), saved planning flags, `operational_added`, derived `effective_included`, and fee amount/unit/scope/currency/original duration. `root_participant_id`, `previous_participant_id`, and destination IDs preserve the movement chain. The history lists linked dated bookings with current participation names; it is not a receipt ledger or an audit of every attendance correction.

The owner catalog at `/participation-types` supports GET (with `include_inactive`), POST, and GET/PUT by ID. Inputs are `name`, `kind`, and `is_active`; updates require `version`. The `0009_participation_types` migration adds shared type definitions and booking associations, resolving existing bookings to their default kind without rewriting saved financial data. Existing businesses receive the three defaults during upgrade, and new businesses receive them on creation.

See the [implementation plan](implementation-plan.md), [monthly planning contract](monthly-planning.md), [resource contract](lesson-resources.md), and [coach policies to validate](coach-review.md).
