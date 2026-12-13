# Product requirements

This document records the approved proof-of-concept (POC) scope for the badminton coaching application. It is planning documentation, not an implemented application. See the [architecture](./architecture.md), [implementation plan](./implementation-plan.md), and [coach review](./coach-review.md). Coach policies marked provisional require validation; the coach review is the authoritative list of open assumptions.

## Purpose and scope

The application helps a badminton coach and his wife manage schedules, students, payments, and lesson costs. Their operation has approximately 100 or more adult and child students, group and private lessons, and assistant coaches engaged when needed. Scheduling is the primary problem, especially when a late signup requires another court or coach.

The POC serves one coaching business and demonstrates the workflows with sample students. Real operational use has not yet been confirmed. It supports phone and desktop browsers and packages the application for both Windows and macOS. Offering subscriptions to other coaching businesses is a later objective.

## People and configuration

The coach and his wife are the initial application users. Assistant coaches are assignable resources; they do not require their own portal in this scope.

Student records contain name, contact details, guardian details where applicable, age group, level, usual classes, and notes. Attendance and payment status are separate records.

Administrators can configure class types and prices, initially covering adult groups, children’s groups, private singles, and private doubles. Trial participation must be representable; its pricing remains subject to coach review. Venues and court types are configurable, although the initial business normally uses one venue.

Court costs use hourly rates by venue and court type. Assistant records contain name, phone number, and an hourly or per-lesson rate. Defaults must remain editable for individual arrangements, including premium courts.

## Monthly planning and scheduling

Regular enrolments specify the weekdays or classes a student usually attends. Preparing a month expands those choices into actual lesson dates, selected by default. After gathering student availability, the coach can uncheck particular dates and review the resulting draft lessons and charges before confirming them.

Monthly fees follow the actual selected lesson count rather than assuming every month contains four occurrences. An adult lesson fee of 65 is an example, not a fixed system rule. Academy closures, including the discussed final week of December, can exclude dates. Dates excluded during planning create neither charges nor missed-lesson credits.

A group lesson may use multiple courts and coaches. The proposed planning guideline of six players per court with one coach is provisional and configurable. The calendar must accommodate recurring group lessons, private lessons, trials, and ad hoc additions or date changes.

When a student joins late, show the effect on headcount, resource needs, and expected lesson income and costs. Flag potential capacity or assignment problems and present options such as adding a court or assistant. Court and assistant arrangements are made manually and have explicit confirmation status. Suggestions must never imply verified availability or completed bookings.

## Attendance, billing, and credits

The coach records actual attendance. A student can move to another suitable lesson; an eligible paid missed lesson can otherwise reduce a later bill. The provisional policy is generous, with no credit expiry, pending coach validation.

Each missed-lesson entitlement must be tracked once. Moving a booking, arranging a makeup, and applying a rollover deduction must not each create an independent benefit for the same original lesson. A makeup consumes the linked entitlement; a deduction consumes it instead. An unpaid cancelled charge must not manufacture a paid credit. Planning exclusions and closures must remain distinguishable from absences after a lesson was billed.

Billing preference belongs to the student: monthly by default, with after-lesson billing and ad hoc overrides supported. The coach sees the amount to request, can copy an individual payment message, and uses **Mark paid** only after receiving the transfer. An Advanced view exposes amounts, partial payments, and outstanding balances. Marking attendance must not mark a bill paid, and marking payment must not mark attendance.

Private doubles are provisionally priced at 100 per hour for the pair, excluding a court example of 40 per hour. Passing through that court cost gives a total charge of 140 and assumed equal shares of 70. These units, pass-through treatment, and equal allocation need coach confirmation. Each student's share can be marked paid independently even though they share the lesson.

## Calendar and financial visibility

The month calendar shows each day’s lessons, times, participant counts, and anticipated profit per lesson and per day. Monthly totals provide a broader view. Phone layouts must keep these details accessible without relying on a large desktop grid.

The working lesson figure is attributable lesson fees minus court and coaching costs. Show unpaid amounts separately so expected income is not confused with money collected. Reconcile makeup and credit adjustments without counting the same paid entitlement as income for both the missed lesson and its replacement.

General monthly expenses, such as shuttlecocks, can be entered by name and amount and deducted separately in the monthly overview. The owner’s coaching cost is included only when manually added. Explain the calculation so users understand which expenses the displayed figure includes.

Currency and timezone remain provisional: the planning defaults are SGD and Asia/Singapore. They require confirmation through the [coach review](./coach-review.md).

## Local application and delivery

The accepted technical direction is Angular 22 with a FastAPI backend and SQLite for the local POC, in one repository with clear layers. The application must have readable functions, focused automated tests, and concise documentation.

One computer hosts the application and authoritative database. Phones and other computers access it through browsers on the same network. Local accounts are the POC authentication approach. Device access must explain when the host is unavailable; independent offline phone synchronization is outside this scope.

Both Windows and macOS deliverables need straightforward installation, startup, and clean uninstallation. Installation must not require the coach to configure a development environment. Upgrades preserve data. Backup and restore must be demonstrated, and uninstallation must not silently destroy user records. Sample data must remain distinguishable from any later live dataset.

## Demonstration acceptance

Demonstrate a complete month using sample students:

1. Generate recurring dates, exclude unavailable dates and the December closure, and confirm the draft. Regenerating or retrying must not duplicate lessons or charges.
2. Add a late participant to a group, expose the extra resource requirement and revised finances, then manually confirm an additional court and assistant.
3. Record attendance and separate payments, including a private pair and a partial payment shown through Advanced.
4. Move one student to a makeup and apply another student’s eligible credit to the next bill. Verify each original entitlement is used only once.
5. Compare calendar totals with lesson costs, unpaid balances, and a general monthly expense.
6. Open the same data on a host computer and phone, verify changes persist, restore a backup, and validate installation and uninstallation on both operating systems.

Automated checks must cover charge generation, exclusion handling, payment balances, credit consumption, and shared-data consistency. Platform delivery is accepted only after testing on the corresponding operating system.

## Deferred work

Managed internet hosting, Google sign-in, PostgreSQL migration, multiple independent businesses, subscription billing, and student or parent portals are future work. Automatic court booking, verified external availability, and assistant messaging are not POC integrations.
