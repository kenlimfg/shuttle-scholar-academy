# Calendar and phone workflows

**Schedule** opens the current month in the business timezone. Choose another month, use Previous/Next, or refresh to load changes made by another operator. The chosen month is retained while switching workspaces; a page reload or sign-out resets it.

The month shows confirmed, open lessons and any earlier standalone sample lessons. Drafts, closed dates, and removed occurrences stay out of the calendar. Counts are lessons and booked participants, not unique students or attendance totals. A move changes the two lessons' headcounts; marking an absence does not remove a booking.

Select a day in the month grid to open its popup. On a phone, days with lessons appear as an agenda and open the same popup. The date is at the top. **Financial metrics** shows owners the daily totals; each lesson card below shows its time, venue, headcount, and any available lesson estimates.

On a confirmed lesson card, owners can choose **Add student to this lesson**, open **Attendance** to record attendance or move a student, or open **Lesson resources** to manage courts and coaches. Each action selects that lesson. **Billing** opens its planning month and retains the existing monthly or per-lesson bills. Paid settles the displayed bill, including its other lessons when billed monthly. Moved bookings keep their original billing month. An unfinished payment recovery takes precedence over calendar navigation.

Use **Add student** to choose a confirmed lesson and add a participant without leaving Schedule. Select an existing student or register a new student inline, then choose the participation type and fee. Trials need an explicit amount, including zero for a free trial; ad hoc bookings can use the lesson's saved fee. Saving updates the roster and calendar counts without changing weekly enrolment, creating a bill, or recording payment. If registration succeeds but the booking fails, the registered student is retained for retry rather than created again. Save or discard unfinished input before closing or switching workspaces. Students' full profiles remain under **Resources → Students**.

Planned lessons retain their saved dates and timezone even if the business default or phone timezone changes. Earlier standalone lessons use the business timezone. The calendar labels each lesson's timezone.

## Figures and permissions

The calendar reuses the [lesson figures](lesson-figures.md) calculations. Income, confirmed resource costs, manual lesson expenses, and estimated profit are shown per lesson and day, separately for each currency. Proposed costs remain separate. Unknown confirmed costs or booking prices make profit incomplete. General monthly expenses belong to Figures and are not spread across calendar days.

Earlier standalone lessons have no supported financial records, so their figures are unavailable. A day containing one of these lessons also has unavailable totals, including days with other confirmed lessons. This prevents a partial sum from appearing complete. Coaches can read lesson details but receive no calendar financial figures or owner workflow controls.

`GET /api/v1/calendar?month=YYYY-MM` is an authenticated, business-scoped read. Omit the month to use the business-local current month. The existing `/api/v1/lessons` API remains unchanged. The calendar adds no records or schema migration.

Phone browser tests use an emulated viewport. A physical phone still needs the running host and trusted network described in the [launcher instructions](../desktop/README.md).
