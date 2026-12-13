import {
  expect,
  test,
  type APIResponse,
  type Locator,
  type Page,
  type PlaywrightTestArgs,
  type Response,
  type TestInfo,
} from '@playwright/test';

import { signIn, type AccountCredentials } from './helpers/accounts.js';
import { randomUUID } from 'node:crypto';
import { createResourceFixture, type ResourceFixture } from './helpers/lesson-resources.js';
import {
  AttendanceStatus,
  BookingStatus,
  ParticipationKind,
  attendanceFor,
  createAttendanceFixture,
  parseAttendanceRoster,
  prepareConfirmedMonth,
  readAttendanceRoster,
  saveAttendance,
  type AttendanceParticipant,
  type AttendanceRoster,
  type AttendanceFixture,
} from './helpers/attendance.js';
import {
  billsForStudent,
  generateCharges,
  parseBill,
  prepareBillingMonth,
  type Bill,
  type BillingMonth,
} from './helpers/billing.js';
import {
  parseCatalogRecord,
  sessionCsrfToken,
  uniqueCatalogSuffix,
  type CatalogRecord,
} from './helpers/catalog.js';
import {
  BillingFrequency,
  PlanningScenario,
  createPlanningFixture,
  lessonsForSlot,
  planningMonth,
  type MonthlyPlan,
  type PlannedLesson,
  type PlanningFixture,
  type PlanningStudent,
} from './helpers/planning.js';

function lessonCard(page: Page, lessonId: string): Locator {
  return page
    .getByRole('region', { name: 'Selected day' })
    .locator(`article[data-lesson-id="${lessonId}"]`);
}

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
}

async function returnToCalendar(page: Page, month: string): Promise<void> {
  const responsePromise: Promise<Response> = page.waitForResponse((response: Response): boolean => {
    const url: URL = new URL(response.url());
    return url.pathname === '/api/v1/calendar' && url.searchParams.get('month') === month;
  });
  await page.getByRole('button', { name: 'Calendar', exact: true }).click();
  expect((await responsePromise).status()).toBe(200);
  await expect(page.locator('#schedule-month')).toHaveValue(month);
}

async function openLessonDay(page: Page, lesson: PlannedLesson): Promise<void> {
  const day: Locator = page.locator(`button[data-date="${lesson.local_date}"]`);
  await day.waitFor({ state: 'attached' });
  if (!(await day.isVisible()))
    await page.getByRole('button', { name: '← Back to calendar', exact: true }).click();
  await day.click();
}

async function showMonthOptions(page: Page): Promise<void> {
  const options: Locator = page.locator('.month-options');
  if ((await options.getAttribute('open')) === null) await options.locator('summary').click();
}

async function expectSeparatedLessonActions(card: Locator): Promise<void> {
  const buttons: Locator = card.locator('button:visible');
  await expect(buttons.first()).toHaveClass('lesson-title-button');
  const separated: boolean = await buttons.evaluateAll((elements: Element[]): boolean => {
    const bounds: DOMRect[] = elements.map((element: Element): DOMRect =>
      element.getBoundingClientRect(),
    );
    return bounds.slice(1).every((current: DOMRect, index: number): boolean => {
      const previous: DOMRect = bounds[index];
      return current.left > previous.right || current.top > previous.bottom;
    });
  });
  expect(separated, 'Adjacent lesson actions should have a gap, including when they wrap').toBe(
    true,
  );
}

async function openLessonFinances(card: Locator, expectedIncome: string): Promise<void> {
  await card.getByText('Lesson options', { exact: true }).click();
  await expect(
    card.locator('.figures-row').getByText(expectedIncome, { exact: true }).first(),
  ).toBeVisible();
}

test('moves an agreed student, then previews a class reschedule and cancellation without changing the usual class', async ({
  page,
}, testInfo: TestInfo): Promise<void> => {
  await signIn(page);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const year: number =
    Number(planningMonth(testInfo, PlanningScenario.CalendarJourney).slice(0, 4)) + 65;
  const month: string = year + '-06';
  const plan: MonthlyPlan = await prepareBillingMonth(page.request, month, fixture);
  const groupDates: readonly PlannedLesson[] = lessonsForSlot(plan, fixture.slot.id);
  const source: PlannedLesson = groupDates[0];
  const startDay: number = Number(source.local_date.slice(-2));
  const extraDate: string = month + '-' + String(startDay + 1).padStart(2, '0');
  const newDate: string = month + '-' + String(startDay + 2).padStart(2, '0');
  const extra: APIResponse = await page.request.post(`/api/v1/monthly-plans/${month}/lessons`, {
    headers: { 'X-CSRF-Token': await sessionCsrfToken(page.request) },
    data: {
      request_id: randomUUID(),
      title: 'Agreed replacement',
      local_date: extraDate,
      start_time: '17:00',
      duration_minutes: 60,
      class_type_id: fixture.classType.id,
      venue_id: null,
      student_ids: [],
      coach_ids: [],
    },
  });
  expect(extra.status()).toBe(201);
  const extraLesson: { id: string } = await extra.json();
  await showMonthOptions(page);
  await page.getByLabel('Month', { exact: true }).fill(month);
  await openLessonDay(page, source);
  await lessonCard(page, source.id).locator('.lesson-title-button').click();
  const person: Locator = page.getByRole('article', {
    name: fixture.students[0].name,
    exact: true,
  });
  await person.locator('summary').click();
  await person.getByRole('button', { name: 'Move student' }).click();
  await page.getByLabel('Replacement lesson').selectOption(extraLesson.id);
  await page.getByRole('button', { name: 'Move student', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: 'No second charge' })).toBeVisible();
  const roster: Locator = page.locator('app-calendar-roster');
  await roster.getByText('Lesson options', { exact: true }).click();
  await roster.getByRole('button', { name: 'Reschedule lesson' }).click();
  await roster.getByLabel('New date').fill(newDate);
  await roster.getByRole('button', { name: 'Review change' }).click();
  await expect(roster).toContainText('Moves to the new date');
  expect((await readAttendanceRoster(page.request, source.id)).participants).toHaveLength(2);
  await roster.getByRole('button', { name: 'Save new date' }).click();
  const panel: Locator = page.getByRole('region', { name: 'Selected day' });
  await expect(panel).toContainText('Lesson rescheduled.');
  await panel.getByRole('button', { name: fixture.slotName, exact: true }).click();
  await expect(roster).toContainText(fixture.students[1].name);
  await expect(roster).not.toContainText(fixture.students[0].name);
  await roster.getByText('Lesson options', { exact: true }).click();
  await roster.getByRole('button', { name: 'Cancel lesson', exact: true }).click();
  await roster.getByRole('button', { name: 'Review change' }).click();
  await roster.getByRole('button', { name: 'Cancel this lesson' }).click();
  await expect(panel).toContainText('Lesson cancelled.');
  expect(
    (await readAttendanceRoster(page.request, extraLesson.id)).participants.map(
      (row: AttendanceParticipant) => row.student_id,
    ),
  ).toEqual([fixture.students[0].id]);
  expect((await readAttendanceRoster(page.request, groupDates[1].id)).participants).toHaveLength(2);
  await expectNoHorizontalOverflow(page);
});

test('adds a student, moves a dated booking, marks attendance, and records payment from the calendar', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(120_000);
  await signIn(page);
  const month: string = planningMonth(testInfo, PlanningScenario.CalendarJourney);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const plan: MonthlyPlan = await prepareBillingMonth(page.request, month, fixture);
  const lessons: readonly PlannedLesson[] = lessonsForSlot(plan, fixture.slot.id);
  const source: PlannedLesson = lessons[0];
  const destination: PlannedLesson = lessons[1];
  const sourceCard: Locator = lessonCard(page, source.id);
  const destinationCard: Locator = lessonCard(page, destination.id);
  await showMonthOptions(page);
  await page.getByLabel('Month', { exact: true }).fill(month);

  await openLessonDay(page, source);
  await expect(sourceCard).toContainText('2 students');
  await expectSeparatedLessonActions(sourceCard);
  await openLessonFinances(sourceCard, 'SGD 130.00');
  await sourceCard.locator('.lesson-title-button').click();
  await page.getByRole('button', { name: 'Add student to this lesson', exact: true }).click();
  const form: Locator = page.getByRole('dialog', { name: 'Add student to a lesson', exact: true });
  await expect(form.getByLabel('Lesson', { exact: true })).toHaveValue(source.id);
  await form.getByRole('button', { name: 'Register new student', exact: true }).click();
  const studentName: string = `Calendar newcomer ${uniqueCatalogSuffix(testInfo)}`;
  await form.getByLabel('Student name', { exact: true }).fill(studentName);
  await form.getByLabel('Fee (SGD)', { exact: true }).fill('30');
  const createdResponse: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === '/api/v1/students' &&
      response.request().method() === 'POST',
  );
  const additionResponse: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/lessons/${source.id}/participants` &&
      response.request().method() === 'POST',
  );
  await form.getByRole('button', { name: 'Add to this lesson', exact: true }).click();
  const created: Response = await createdResponse;
  expect(created.status()).toBe(201);
  const studentPayload: unknown = await created.json();
  const savedStudent: CatalogRecord = parseCatalogRecord(studentPayload);
  const addedResponse: Response = await additionResponse;
  expect(addedResponse.status()).toBe(201);
  const addedPayload: unknown = await addedResponse.json();
  const added: AttendanceRoster = parseAttendanceRoster(addedPayload);
  const student: PlanningStudent = {
    id: savedStudent.id,
    name: studentName,
    billing_frequency: BillingFrequency.AfterLesson,
  };
  await expect(form.getByRole('list')).toContainText(studentName);
  await form.getByRole('button', { name: 'Close', exact: true }).click();
  await expect(form).toHaveCount(0);
  const inlineCard: Locator = page.getByRole('article', { name: student.name, exact: true });
  await inlineCard.getByRole('button', { name: 'Absent', exact: true }).click();
  await expect(inlineCard.getByRole('button', { name: 'Absent' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  const participant: AttendanceParticipant = attendanceFor(added, student.id);
  expect(
    attendanceFor(await readAttendanceRoster(page.request, source.id), student.id)
      .attendance_status,
  ).toBe(AttendanceStatus.Absent);
  await page.getByRole('button', { name: 'All Present' }).click();
  await expect(inlineCard.getByRole('button', { name: 'Absent' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await page.getByRole('button', { name: 'Undo', exact: true }).click();
  await page.locator('app-calendar-roster .back').click();
  await expect(sourceCard).toContainText('3 students');
  await openLessonFinances(sourceCard, 'SGD 160.00');
  await sourceCard.getByRole('button', { name: 'Manage bookings and notes' }).click();
  await expect(page.getByLabel('Lesson', { exact: true })).toHaveValue(source.id);
  const attendanceCard: Locator = page.getByRole('article', {
    name: `${student.name} attendance`,
    exact: true,
  });
  await attendanceCard.getByText('Booking details', { exact: true }).click();
  await attendanceCard.getByRole('button', { name: 'Move student', exact: true }).click();
  await expect(page.getByLabel('Destination month', { exact: true })).toHaveValue(month);
  const destinationRead: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/lessons/${destination.id}/attendance`,
  );
  await page.getByLabel('Destination lesson', { exact: true }).selectOption(destination.id);
  expect((await destinationRead).status()).toBe(200);
  const movedResponse: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/participants/${participant.id}/move` &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Save move', exact: true }).click();
  expect((await movedResponse).status()).toBe(200);
  await expect(attendanceCard).toContainText('Moved');
  const movedSource: AttendanceRoster = await readAttendanceRoster(page.request, source.id);
  expect(attendanceFor(movedSource, student.id)).toMatchObject({
    booking_status: BookingStatus.Moved,
    attendance_status: AttendanceStatus.Absent,
    moved_to_lesson_id: destination.id,
  });
  await returnToCalendar(page, month);
  await openLessonDay(page, source);
  await expect(sourceCard).toContainText('2 students');
  await openLessonFinances(sourceCard, 'SGD 130.00');
  await openLessonDay(page, destination);
  await expect(destinationCard).toContainText('3 students');
  await openLessonFinances(destinationCard, 'SGD 160.00');

  await destinationCard
    .getByRole('button', { name: 'Manage bookings and notes', exact: true })
    .click();
  await expect(page.getByLabel('Lesson', { exact: true })).toHaveValue(destination.id);
  await attendanceCard
    .getByLabel(`Attendance for ${student.name}`, { exact: true })
    .selectOption(AttendanceStatus.Present);
  const destinationRoster: AttendanceRoster = await readAttendanceRoster(
    page.request,
    destination.id,
  );
  const destinationParticipant: AttendanceParticipant = attendanceFor(
    destinationRoster,
    student.id,
  );
  await saveAttendance(page, destinationParticipant.id);
  await returnToCalendar(page, month);
  await openLessonDay(page, destination);
  await destinationCard.getByText('Lesson options', { exact: true }).click();
  await destinationCard.getByRole('button', { name: 'Billing', exact: true }).click();
  await expect(page.getByLabel('Month', { exact: true })).toHaveValue(month);
  const billing: BillingMonth = await generateCharges(page, month);
  const bills: readonly Bill[] = billsForStudent(billing, student.id);
  expect(bills).toHaveLength(1);
  const bill: Bill = bills[0];
  expect(bill).toMatchObject({ total_minor: 3000, received_minor: 0, balance_minor: 3000 });
  expect(bill.charges).toHaveLength(1);
  expect(bill.charges[0].lesson_id).toBe(source.id);
  const paid: Locator = page
    .locator(`[data-bill-id="${bill.id}"]`)
    .getByRole('button', { name: 'Mark paid', exact: true });
  const settlement: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/bills/${bill.id}/settle` &&
      response.request().method() === 'POST',
  );
  await paid.click();
  const settlementResponse: Response = await settlement;
  expect(settlementResponse.status()).toBe(200);
  const paidPayload: unknown = await settlementResponse.json();
  expect(parseBill(paidPayload)).toMatchObject({
    total_minor: 3000,
    received_minor: 3000,
    balance_minor: 0,
  });
  await expect(
    page.getByRole('region', { name: /^Paid\b/ }).locator(`[data-bill-id="${bill.id}"]`),
  ).toBeVisible();
  await returnToCalendar(page, month);
  await page.screenshot({
    path: testInfo.outputPath('calendar-completed-journey.png'),
    fullPage: true,
  });
  await openLessonDay(page, destination);
  await expect(destinationCard).toContainText('3 students');
  await openLessonFinances(destinationCard, 'SGD 160.00');
  const dayFigures: Locator = page.locator('details.day-finances');
  await dayFigures.getByText('Day finances', { exact: true }).click();
  await expect(dayFigures.getByText('SGD 160.00', { exact: true }).first()).toBeVisible();
  await expect(sourceCard).toHaveCount(0);
  await expectNoHorizontalOverflow(page);
  await page.screenshot({ path: testInfo.outputPath('calendar-lesson-details.png') });
  await destinationCard.getByRole('button', { name: 'Lesson resources', exact: true }).click();
  await expect(page.getByLabel('Resource month', { exact: true })).toHaveValue(month);
  await expect(page.getByLabel('Lesson', { exact: true })).toHaveValue(destination.id);

  const calendarResponse: APIResponse = await page.request.get(`/api/v1/calendar?month=${month}`);
  expect(calendarResponse.status()).toBe(200);
  const calendarPayload: unknown = await calendarResponse.json();
  expect(calendarPayload).toMatchObject({
    month,
    lessons: expect.arrayContaining([
      expect.objectContaining({
        id: source.id,
        participant_count: 2,
        figures: expect.arrayContaining([
          expect.objectContaining({
            attributable_income_minor: 13000,
            estimated_profit_minor: 13000,
          }),
        ]),
      }),
      expect.objectContaining({
        id: destination.id,
        participant_count: 3,
        figures: expect.arrayContaining([
          expect.objectContaining({
            attributable_income_minor: 16000,
            estimated_profit_minor: 16000,
          }),
        ]),
      }),
    ]),
    days: expect.arrayContaining([
      expect.objectContaining({
        date: destination.local_date,
        figures: expect.arrayContaining([
          expect.objectContaining({
            attributable_income_minor: 16000,
            outstanding_fees_minor: 13000,
            estimated_profit_minor: 16000,
          }),
        ]),
      }),
    ]),
  });
});

test('adds a free trial from a day popup and protects unfinished entries', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  await signIn(page);
  const year: number =
    Number(planningMonth(testInfo, PlanningScenario.CalendarJourney).slice(0, 4)) + 41;
  const month: string = `${year}-06`;
  const fixture: AttendanceFixture = await createAttendanceFixture(page.request, testInfo);
  const plan: MonthlyPlan = await prepareConfirmedMonth(page.request, month);
  const lesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  await showMonthOptions(page);
  await page.getByLabel('Month', { exact: true }).fill(month);

  const day: Locator = page.locator(`button[data-date="${lesson.local_date}"]`);
  await day.click();
  await lessonCard(page, lesson.id).locator('.lesson-title-button').click();
  const popup: Locator = page.getByRole('dialog');
  const addStudent: Locator = page.getByRole('button', {
    name: 'Add student to this lesson',
    exact: true,
  });
  await addStudent.click();
  await popup.getByLabel('Student', { exact: true }).selectOption(fixture.trialStudent.id);
  await popup.getByRole('button', { name: 'Close', exact: true }).click();
  await popup.getByRole('button', { name: 'Discard entry and close', exact: true }).click();
  await expect(addStudent).toBeVisible();
  await addStudent.click();
  await expect(popup.getByLabel('Student', { exact: true })).toHaveValue('');
  await popup.getByLabel('Student', { exact: true }).selectOption(fixture.trialStudent.id);
  await popup
    .getByLabel('Participation type', { exact: true })
    .selectOption(ParticipationKind.Trial);
  await expect(
    popup.getByRole('button', { name: 'Add to this lesson', exact: true }),
  ).toBeDisabled();
  const fee: Locator = popup.getByLabel('Fee (SGD)', { exact: true });
  await fee.fill('0');
  await fee.press('Escape');
  await expect(popup.getByRole('alert')).toContainText('discards this unfinished entry');
  const keepEditing: Locator = popup.getByRole('button', { name: 'Keep editing', exact: true });
  await expect(keepEditing).toBeFocused();
  await expect(fee).toBeHidden();
  await keepEditing.press('Enter');
  await expect(fee).toBeFocused();
  await expect(fee).toHaveValue('0');
  await expect(popup.getByLabel('Student', { exact: true })).toHaveValue(fixture.trialStudent.id);
  await popup.getByRole('button', { name: 'Add to this lesson', exact: true }).click();
  await expect(popup.getByRole('list')).toContainText(fixture.trialStudent.name);
  const roster: AttendanceRoster = await readAttendanceRoster(page.request, lesson.id);
  expect(attendanceFor(roster, fixture.trialStudent.id)).toMatchObject({
    kind: 'trial',
    fee_amount_minor: 0,
    operational_added: true,
  });
  await expectNoHorizontalOverflow(page);
  await page.screenshot({ path: testInfo.outputPath('schedule-trial-popup.png') });
  await popup.getByRole('button', { name: 'Close', exact: true }).click();
  await page.locator('app-calendar-roster .back').click();
  await expect(lessonCard(page, lesson.id)).toContainText('7 students');
});

test('adds one dated lesson and resolves its resource warning without leaving the calendar', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  if (testInfo.project.use.isMobile) await page.setViewportSize({ width: 320, height: 720 });
  await signIn(page);
  const fixture: ResourceFixture = await createResourceFixture(page.request, testInfo);
  const year: number =
    Number(planningMonth(testInfo, PlanningScenario.CalendarJourney).slice(0, 4)) + 58;
  const month: string = `${year}-08`;
  const date: string = month + '-11';
  await showMonthOptions(page);
  await page.getByLabel('Month', { exact: true }).fill(month);
  await page.locator(`[data-date="${date}"]`).click();
  await page.getByRole('button', { name: 'Add lesson', exact: true }).click();
  const form: Locator = page.getByRole('dialog', { name: 'Add lesson' });
  await expect(form.getByLabel('Date', { exact: true })).toHaveValue(date);
  await form.getByLabel('Start with').selectOption(fixture.slot.id);
  const title: string = `Extra practice ${testInfo.project.name}`;
  await form.getByLabel('Lesson name').fill(title);
  await form.getByRole('button', { name: 'Save lesson' }).click();
  await expect(form).toHaveCount(0);
  const panel: Locator = page.getByRole('region', { name: 'Selected day' });
  const dateButton: Locator = page.locator(`[data-date="${date}"]`);
  await expect(dateButton).toHaveAttribute('aria-label', /needs a court or coach/);
  const shortage: Locator = panel.getByRole('button', {
    name: /Needs 1 more court and 1 more coach/,
  });
  await expectNoHorizontalOverflow(page);
  await shortage.focus();
  await shortage.press('Enter');
  await panel.getByRole('checkbox', { name: fixture.firstCourt.name, exact: true }).check();
  await panel.getByRole('button', { name: 'Save courts' }).click();
  await panel.getByRole('button', { name: /Needs 1 more coach/ }).click();
  await panel.getByRole('checkbox', { name: fixture.firstCoach.name, exact: true }).check();
  await panel.getByRole('button', { name: 'Save coaches' }).click();
  await expect(dateButton).not.toHaveAttribute('aria-label', /needs a court or coach/);
  await expect(shortage).toHaveCount(0);
  await expect(panel).toContainText(fixture.firstCoach.name);
  await panel.getByRole('button', { name: title, exact: true }).press('Enter');
  await expect(panel.getByRole('article')).toHaveCount(6);
  await panel.locator('app-calendar-roster .back').press('Enter');
  await expect(panel.locator('.lesson-title-button')).toBeFocused();
  await expectNoHorizontalOverflow(page);
});

test('copies courts only to selected dates and changes the teaching coach for one lesson', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  await signIn(page);
  // Other test months share regular-class defaults; this usual coach adds no cost to them.
  const fixture: ResourceFixture = await createResourceFixture(page.request, testInfo, 0);
  await page.getByRole('button', { name: 'Regular classes', exact: true }).click();
  const regular: Locator = page.getByRole('article', { name: fixture.slot.name, exact: true });
  await regular.getByRole('button', { name: 'Edit', exact: true }).click();
  const form: Locator = page.getByRole('form', { name: 'Regular class details' });
  await form.getByRole('checkbox', { name: fixture.firstCoach.name, exact: true }).check();
  await form.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(regular).toContainText('Usual teaching coaches: ' + fixture.firstCoach.name);
  const year: number =
    Number(planningMonth(testInfo, PlanningScenario.CalendarJourney).slice(0, 4)) + 61;
  const month: string = year + '-02';
  const plan: MonthlyPlan = await prepareConfirmedMonth(page.request, month);
  const [source, target, untouched]: readonly PlannedLesson[] = lessonsForSlot(
    plan,
    fixture.slot.id,
  );
  await page.getByRole('button', { name: 'Calendar', exact: true }).click();
  await showMonthOptions(page);
  await page.getByLabel('Month', { exact: true }).fill(month);
  await openLessonDay(page, source);
  const card: Locator = lessonCard(page, source.id);
  await expect(card).toContainText(fixture.firstCoach.name);
  await card.getByRole('button', { name: /Change courts/ }).click();
  const editor: Locator = page.locator('app-calendar-assignments');
  await editor.getByRole('checkbox', { name: fixture.secondCourt.name, exact: true }).check();
  await editor.getByText('Other court numbers', { exact: true }).click();
  await editor.getByLabel('Booked court numbers', { exact: true }).fill('17, 18');
  await editor.getByText('Also use these courts on other dates', { exact: true }).click();
  await editor.locator(`input[value="${target.id}"]`).check();
  await editor.getByRole('button', { name: 'Save courts for 2 lessons' }).click();
  await expect(card).toContainText(fixture.secondCourt.name);
  await expect(card).toContainText('Court 17');
  await card.getByRole('button', { name: /Change coaches/ }).click();
  await editor.getByRole('checkbox', { name: fixture.firstCoach.name, exact: true }).uncheck();
  await editor.getByRole('checkbox', { name: fixture.secondCoach.name, exact: true }).check();
  await editor.getByRole('button', { name: 'Save coaches' }).click();
  await expect(card).toContainText(fixture.secondCoach.name);
  await openLessonDay(page, target);
  await expect(lessonCard(page, target.id)).toContainText(fixture.secondCourt.name);
  await expect(lessonCard(page, target.id)).toContainText('Court 18');
  await expect(lessonCard(page, target.id)).toContainText(fixture.firstCoach.name);
  await openLessonDay(page, untouched);
  await expect(lessonCard(page, untouched.id)).toContainText('Add courts');
  await expect(lessonCard(page, untouched.id)).toContainText(fixture.firstCoach.name);
  await expectNoHorizontalOverflow(page);
});

test('shows confirmed lesson details to a coach while withholding owner figures and actions', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  await signIn(page);
  const permissionYear: number =
    Number(planningMonth(testInfo, PlanningScenario.CalendarJourney).slice(0, 4)) + 20;
  const month: string = `${permissionYear}-04`;
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const plan: MonthlyPlan = await prepareBillingMonth(page.request, month, fixture);
  const lesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  const csrfToken: string = await sessionCsrfToken(page.request);
  const coach: AccountCredentials = {
    email: `calendar-coach-${uniqueCatalogSuffix(testInfo)}@example.com`,
    password: 'Fictional-calendar-coach-2026!',
  };
  const created: APIResponse = await page.request.post('/api/v1/auth/users', {
    headers: { 'X-CSRF-Token': csrfToken },
    data: { ...coach, display_name: 'Calendar coach', role: 'coach' },
  });
  expect(created.status()).toBe(201);
  const signedOutResponse: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === '/api/v1/auth/logout' &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  expect((await signedOutResponse).status()).toBe(204);
  await expect(page.getByRole('heading', { name: 'Sign in', exact: true })).toBeVisible();
  await signIn(page, coach);
  await showMonthOptions(page);
  await page.getByLabel('Month', { exact: true }).fill(month);

  await expect(page.getByRole('button', { name: 'Add student', exact: true })).toHaveCount(0);
  await openLessonDay(page, lesson);
  const card: Locator = lessonCard(page, lesson.id);
  await expect(card).toContainText('2 students');
  await expect(card).toContainText(lesson.title);
  await expect(card.getByRole('button')).toHaveCount(0);
  await expect(page.getByText('Day finances', { exact: true })).toHaveCount(0);
  await expect(page.getByText(/SGD\s+[\d,.]+/)).toHaveCount(0);
  await expectNoHorizontalOverflow(page);

  const response: APIResponse = await page.request.get(`/api/v1/calendar?month=${month}`);
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  expect(payload).toMatchObject({
    month,
    lessons: expect.arrayContaining([
      expect.objectContaining({ id: lesson.id, participant_count: 2, figures: null }),
    ]),
    days: expect.arrayContaining([
      expect.objectContaining({ date: lesson.local_date, figures: null }),
    ]),
  });
  expect(JSON.stringify(payload)).not.toContain('attributable_income_minor');
  const deniedReport: APIResponse = await page.request.get(`/api/v1/reports?month=${month}`);
  expect(deniedReport.status()).toBe(403);
});
