# Calendar and phone workflows

**Calendar** opens the full current month in the business timezone on phones and desktops. The current week is shaded; **Today** returns to it. Use the arrows to move a month, or **Calendar options** to jump to a month or refresh. Dates show lesson counts only; empty dates remain selectable.

Tap a date to see a separate card for each lesson: time, venue, expected students, confirmed courts and teaching coaches. Owners can select the court or coach row even when there is no shortage. Courts change on one lesson by default. For a block booking, explicitly choose **Also use these courts on other dates**. These are records of arrangements already made, not requests to the venue. A triangle flags a date where a lesson needs more confirmed courts or teaching coaches. Suggested coaches and consultants do not count unless assigned to teach.

Select the lesson name to mark attendance. **All Present** marks only unmarked students; **Undo** reverses the last attendance change if the roster is still current. **Back** returns to the day. Earlier standalone samples are read-only.

**Add lesson** on any date creates one published lesson. Start with the usual time, venue, class type and enrolled students from a regular class, or choose **Start from scratch**. It does not create a new regular class, change the usual roster or generate a bill. The action beside the month heading opens its plan even if the month is empty. Confirmed regular lessons and individual dated lessons are visible on the calendar; closed or inactive dates and other draft lessons are not.

**Add student to this lesson** on the roster lets you choose an existing student or register a new student or trial for this date. Trials require an explicit fee, including zero for a free trial. Registration persists if the booking fails; retry the booking instead of registering the student again. Save or discard pending input before changing views.

For a private lesson, select **Who’s teaching?** on **Add lesson**. A regular class can instead have usual teaching coaches. Editing that default does not change past or already-generated lessons; change the coach row for a one-date substitution.

When one student agrees to a different lesson, expand their name in the roster and use **Move student**. When the class itself must change, open **Lesson options** on the roster and review the student-by-student outcomes before saving. A replacement date needs its own court and teaching arrangements. Existing receipts stay on record; partial and credit-funded payments are not automatically converted into carryovers.

For broader booking moves, notes, billing or assignments, open **Lesson options**. The lesson context is carried across and **Back to calendar** restores the date. Billing a monthly student settles the monthly bill, not just the selected booking. An outstanding payment recovery takes precedence over a new payment.

Planned lessons retain their saved dates and timezone even if the business default or phone timezone changes. Earlier standalone lessons use the business timezone. The calendar labels each lesson's timezone.

## Figures and permissions

Owners can open **Day finances** or expand an individual lesson’s **Lesson options** for estimates. The calendar reuses the [lesson figures](lesson-figures.md) calculations. Income, confirmed resource costs, manual lesson expenses, and estimated profit are shown per lesson and day, separately for each currency. Proposed costs remain separate. Unknown confirmed costs or booking prices make profit incomplete. General monthly expenses belong to Figures and are not spread across calendar days.

Earlier standalone lessons have no supported financial records, so their figures are unavailable. A day containing one of these lessons also has unavailable totals, including days with other confirmed lessons. This prevents a partial sum from appearing complete. Coaches can read lesson details but receive no calendar financial figures or owner workflow controls.

`GET /api/v1/calendar?month=YYYY-MM` is an authenticated, business-scoped read. Omit the month to use the business-local current month. The existing `/api/v1/lessons` API remains unchanged. The calendar read does not create records. The owner-only dated-lesson action is a separate write.

Phone browser tests use an emulated viewport. A physical phone still needs the running host and trusted network described in the [launcher instructions](../desktop/README.md).

## Calendar UX discussion log

[Open the standalone, interactive calendar mock-up](mockups/coach-calendar.html). It uses fictional lessons and browser-local changes, not the application database. **Reset sample data** restores the demo. The earlier **11 December → Friday juniors** attendance example is still available.

**Courts, teaching coaches and planning — prototype walkthrough:**

- Open **29 December → Tuesday adults**. Record courts **17 and 18** as confirmed by the venue. Replace Mei Lin with Alvin and Aisha for this date. Only coaches selected to teach count; a consultant does not count simply by being present. Check that the private lesson that evening and the previous Tuesday are unchanged.
- Courts can vary each week. For a block booking, choose **Also use these courts on other dates** and select just the dates the venue confirmed. Without that choice, only the open lesson changes.
- Use **Add lesson → Start from scratch** for a private booking; choose one or both teaching coaches when recording the decision. Usual teaching coaches for a recurring class can be set under **Regular classes**.
- Go to **January → Plan January → Tuesday adults → Lesson dates**. Skip the 5 January group lesson and try **Undo**. If left skipped when publishing, that evening’s private lesson still goes ahead. There is no whole-day or date-range action.
- In the same class, expand **Students** to review individual replies. If any student still has dates awaiting a reply, **Confirm January** offers a choice: review the outstanding replies or publish the lessons anyway. Publishing does not confirm anyone’s reply or create bills.
- Open **View plan → Re-open plan** to make a correction after confirmation. The published lessons stay on the calendar while you edit. Confirm again to apply the changes, or discard the edits to keep the published plan.
- If one student agrees to move, start from their name on the roster. For the rarer case where the entire published lesson changes, use **Lesson options** on its roster and review the affected students before saving. These are simulations, not financial transactions.

**Mock-up feedback:** The user tested the collapsible student list, re-opening a confirmed plan, the pending-reply warning, and the revised class cards. These workflows are now implemented in the working application; the standalone mock-up remains independent. The coach’s own feedback has not yet been recorded.

**Working app feedback:** The user completed all three demo tasks and found the calendar more intuitive. They asked for clearer spacing on the advance-notice actions and lesson totals, and distinct visual treatments for confirmed and awaiting replies. The **Lesson details and planning tools** section and **Lesson resources** remain topics for a separate UX discussion.

**Windows pilot handoff (11 December 2026):** The calendar and formatting changes were packaged as an unsigned Windows x64 release candidate. The frozen executable passed the workflow, backup/restore and managed-installation checks. A separate test upgraded fictional data from schema 0009 to 0011 and verified the previous records and automatic backup. No live installation was upgraded. Further simplification of the two advanced screens is a separate milestone.

### 11 December 2026

**Agreed direction** — design discussion only, not a description of shipped changes.

- Make the calendar the starting point for everyday work. The coach should be able to find a lesson first rather than decide which part of the app to open. Keep setup such as coach-to-court ratios and court rates in Settings.
- Open on the **whole month**, with a darker accent across the **current week**. Tap a date to see that day's lessons.
- In each month cell, show the date and only the lesson count (for example, “3 lessons”). Empty days show just the date. Keep times in the day view so the month stays readable on a phone.
- Tapping an empty date shows **No lessons scheduled** and one **Add lesson** button. The new lesson form starts with that date already filled in.
- In the day view, list lessons in time order. Show the start and end time with the class name, then the venue and student count underneath.
- Show the assigned coach names on their own line and let them wrap on phones. If nobody is assigned, show **No coach assigned**.
- Flag lessons that have too few courts or coaches in both views: the month identifies the affected date, and the day identifies the specific lesson.
- Keep the lesson warning short and specific, such as **⚠ Needs 1 more court**. Tapping the message opens the assignments for that lesson; tapping the lesson itself still opens the student list.
- Selecting a lesson opens its student list within the calendar. The coach should not have to open a separate Attendance page or select the lesson again.
- Give the student list a visible **Back** button. It returns to the calendar view the coach came from, on the same date, rather than resetting to today. Navigating back should not require a browser gesture.

- Mark attendance one student at a time. Tapping **Present** or **Absent** saves that student's mark immediately, shows **Saved**, and offers **Undo** to restore their previous mark. There is no separate class-wide save step.
- **All Present** marks only the selected lesson's unmarked students present. Anyone already marked **Absent** or **Present** stays that way. One **Undo** restores only the marks changed by that tap.

**Proposed shortage indicator:** Keep the current-week shading and lesson count unchanged. Add one small, high-contrast warning triangle beside the count on an affected date, even if several lessons have shortages. When a warning is present, show one calendar key: “⚠ Needs a court or coach”. Include the warning in the date's accessible name; the whole date remains the tap target. In the day view, use the same icon and a short label on the affected lesson, such as “Needs 1 more court and 1 more coach”. A muted rust accent supports the icon and text, but does not carry the meaning on its own. Do not add an “OK” badge to other lessons.

**Adding a lesson:** Offer regular classes first so the coach can reuse the usual time, venue and students for the selected date. Also offer **Start from scratch**. The suggested layout uses the same lesson form, prefilled or blank except for the date, rather than stacking pop-ups. Saving here adds one dated lesson, not a new weekly class.

**Regular classes and monthly lists:** Keep a usual student list for each regular class. When planning a month, include those students by default so the coach only changes exceptions. This means **expected**, not **present**. Skipping a month keeps the student on the usual list for the next month. If a student stops coming, the coach can remove them from that regular class without deleting the student or changing past records.

**Monthly exceptions:** Tap a student in the month's class list to see their scheduled dates. Unticking one Saturday changes only that date. The student remains expected on the other Saturdays and stays on the regular class list.

**Agreed placement:** Monthly planning belongs in **Calendar**, not a separate tab. Put a single action beside the displayed month heading (for example, **January 2027 · Plan January**), visible even if the calendar is empty. It opens that month's plan without asking for the month again. **Back to calendar** returns to the same month. **Regular classes** is for the usual class lists, and **Settings** is for rates and ratios. Label a whole-month exception **Skip January**; reserve **Remove from Saturday Juniors** for changes to the regular class list.

**Draft and confirmation:** Monthly planning saves changes automatically as a draft. If the coach leaves, the calendar button reads **Continue planning** so he can resume. Once he has reviewed the month, **Confirm January** puts the lessons on the calendar. “Ready to teach” was an explanation, not a button label or status; confirmation does not mean every court and coach has been assigned.

### Billing and advance notice: interface review

**Existing build:** Excluding a date during planning avoids the charge; it is not an absence or a credit. If a replacement date is known, a confirmed booking can be moved across months without charging twice. For an absent student with a fully paid lesson charge, the owner can use **Missed lessons** to approve either a later makeup without a second charge or a deduction from a later bill. The same paid lesson cannot fund both. Approval and application are manual. An unpaid charge can be waived, not rolled forward as paid credit; a partially paid charge cannot be rolled over under the current rules. See [missed lessons](missed-lessons.md) and [billing](billing.md).

**Coach's monthly routine:** The usual dates are preselected to help the coach plan, but he waits for the student to confirm before billing them. No reply is not confirmation. In a December with five Tuesdays, a student who confirms four is billed for four; the fifth creates no rollover. A student who confirms all five is billed for five.

**Proposed planning display:** Show **Awaiting reply** beside each student's name until the coach records their response. If all the usual dates work, he can mark **Dates confirmed** without editing the list. Otherwise, he unticks the unavailable dates first. This records the student's availability, not attendance, payment or confirmation of the whole month's plan.

**Likely billing routine (to verify with the coach):** He usually appears to wait for everyone in the class to reply before billing. Treat that as the expected flow, not a confirmed rule that locks the whole class. A summary such as **8 confirmed · 2 awaiting reply** would show what is outstanding.

**Agreed direction for advance notice:** Use **Can't attend** on the student's dated booking, separate from marking attendance. For an already-paid lesson, the coach first offers another lesson in the same week. If the student accepts, the payment covers that replacement. If the student cannot attend another lesson that week, carry the paid lesson into the next month. A same-week replacement and a rollover are alternatives, not two benefits.

**Proposed calendar flow:** Offer **Find a lesson this week** first and **Carry over to next month** as the alternative. Opening the choices does not itself move a booking or apply a credit. Keep a rollover visible the following month so the coach need not remember it. This proposal was subsequently implemented; see the [advance-notice workflow](missed-lessons.md). Marking **Absent** alone still does not free the place or change the bill.

**Other calendar journeys to keep visible:** Add a late student or trial to an existing lesson and see any resulting court or coach shortage. When recording payment from a lesson, make clear whether it settles just that lesson or the student's whole monthly bill.

**Last-minute change in the five-Tuesday example (clarified 13 December 2026):** If a student paid for all five December Tuesdays but cannot attend one, the December bill stays paid. If no same-week replacement works and the student confirms four January Tuesdays, they attend all four but pay for only three. The carried lesson covers one January date; it is not also available for an extra makeup.

**Monthly billing:** The coach messages each student individually with the amount to transfer. In **Billing → Prepare bills**, the four-Tuesday example at S$65 per lesson leaves **S$195** to request. **Copy message** copies the explanation for the coach to paste into WhatsApp; it neither sends the message nor marks the student paid. **Mark paid** is a separate action for when the transfer arrives. Students still **Awaiting dates** are listed separately. See the [billing guide](billing.md#recording-payment) for the working flow or try the standalone [January billing mock-up](mockups/coach-billing.html) with fictional bills.

### Questions raised during the initial calendar discussion

- **Court arrangements while waiting for replies:** It is not yet known whether the coach books courts before every student has replied. Proposed design: let him review court needs and record a manual booking from the draft month without confirming anyone's dates, publishing the month, or generating bills. This leaves both orders possible.
- **A change to the whole lesson:** If a venue closes after the month is confirmed, draft closures and individual student moves do not cover the whole class. Consider **Reschedule lesson** and **Cancel lesson** on that date, with a preview of the affected students and any paid bookings. Do not mark the whole roster absent or change the weekly class by mistake.
- **A place freed by advance notice:** Decide when **Can't attend** should take the student out of that date's expected headcount, so court/coach warnings and **All Present** reflect who is actually expected. Keep the paid booking's history and any rollover separate.

These were questions at the time, not prerequisites for using the app. The workflows above describe the subsequent decisions: record confirmed arrangements, review whole-class changes separately, and release a place when advance notice is saved.
