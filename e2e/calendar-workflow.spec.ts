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
import {
  AttendanceStatus,
  BookingStatus,
  ParticipationKind,
  addLessonParticipant,
  attendanceFor,
  readAttendanceRoster,
  saveAttendance,
  type AttendanceParticipant,
  type AttendanceRoster,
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
  CatalogCollection,
  saveCatalogForm,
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
  return page.locator(`article[data-lesson-id="${lessonId}"]`);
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
  await page.getByRole('button', { name: 'Schedule', exact: true }).click();
  expect((await responsePromise).status()).toBe(200);
  await expect(page.getByLabel('Month', { exact: true })).toHaveValue(month);
}

async function selectCalendarLesson(page: Page, lesson: PlannedLesson): Promise<Locator> {
  await lessonCard(page, lesson.id)
    .getByRole('button', { name: 'View lesson', exact: true })
    .click();
  const details: Locator = page.getByRole('region', { name: 'Selected lesson', exact: true });
  await expect(details).toContainText(lesson.title);
  return details;
}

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
  await page.getByLabel('Month', { exact: true }).fill(month);
  await page.getByLabel('Month', { exact: true }).press('Tab');
  await expect(lessonCard(page, source.id)).toContainText('2 players');
  await expect(lessonCard(page, source.id)).toContainText('SGD 130.00');

  await page.getByRole('button', { name: 'Add student', exact: true }).click();
  await page.getByRole('button', { name: 'New student', exact: true }).click();
  const form: Locator = page.getByRole('form', { name: 'Student details', exact: true });
  const studentName: string = `Calendar newcomer ${uniqueCatalogSuffix(testInfo)}`;
  await form.getByLabel('Student name', { exact: true }).fill(studentName);
  await form
    .getByLabel('Billing frequency', { exact: true })
    .selectOption(BillingFrequency.AfterLesson);
  const savedStudent: CatalogRecord = await saveCatalogForm(page, form, CatalogCollection.Students);
  const student: PlanningStudent = {
    id: savedStudent.id,
    name: studentName,
    billing_frequency: BillingFrequency.AfterLesson,
  };
  await expect(page.getByRole('article', { name: studentName, exact: true })).toBeVisible();
  await returnToCalendar(page, month);

  const sourceDetails: Locator = await selectCalendarLesson(page, source);
  await sourceDetails.getByRole('button', { name: 'Attendance and moves', exact: true }).click();
  await expect(page.getByLabel('Attendance month', { exact: true })).toHaveValue(month);
  await expect(page.getByLabel('Lesson', { exact: true })).toHaveValue(source.id);
  const added: AttendanceRoster = await addLessonParticipant(
    page,
    source.id,
    student,
    ParticipationKind.AdHoc,
    '30',
  );
  const participant: AttendanceParticipant = attendanceFor(added, student.id);
  const attendanceCard: Locator = page.getByRole('article', {
    name: `${student.name} attendance`,
    exact: true,
  });
  await attendanceCard
    .getByLabel(`Attendance for ${student.name}`, { exact: true })
    .selectOption(AttendanceStatus.Absent);
  const marked: AttendanceRoster = await saveAttendance(page, participant.id);
  expect(attendanceFor(marked, student.id).attendance_status).toBe(AttendanceStatus.Absent);
  await returnToCalendar(page, month);
  await expect(lessonCard(page, source.id)).toContainText('3 players');
  await expect(lessonCard(page, source.id)).toContainText('SGD 160.00');

  await selectCalendarLesson(page, source);
  await sourceDetails.getByRole('button', { name: 'Attendance and moves', exact: true }).click();
  await expect(page.getByLabel('Lesson', { exact: true })).toHaveValue(source.id);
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
  await expect(lessonCard(page, source.id)).toContainText('2 players');
  await expect(lessonCard(page, source.id)).toContainText('SGD 130.00');
  await expect(lessonCard(page, destination.id)).toContainText('3 players');
  await expect(lessonCard(page, destination.id)).toContainText('SGD 160.00');

  const destinationDetails: Locator = await selectCalendarLesson(page, destination);
  await destinationDetails
    .getByRole('button', { name: 'Attendance and moves', exact: true })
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
  await selectCalendarLesson(page, destination);
  await destinationDetails.getByRole('button', { name: 'Billing', exact: true }).click();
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
    .getByRole('checkbox', { name: /^Paid:/ });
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
  await expect(paid).toBeChecked();
  await returnToCalendar(page, month);
  await expect(lessonCard(page, destination.id)).toContainText('3 players');
  await expect(lessonCard(page, destination.id)).toContainText('SGD 160.00');
  await page.locator(`button[data-date="${destination.local_date}"]`).click();
  const dayFigures: Locator = page.getByRole('region', {
    name: 'Selected day figures',
    exact: true,
  });
  await expect(dayFigures).toContainText('SGD 160.00');
  await expect(lessonCard(page, source.id)).toHaveCount(0);
  await expect(lessonCard(page, destination.id)).toBeVisible();
  await selectCalendarLesson(page, destination);
  await expectNoHorizontalOverflow(page);
  await page.screenshot({
    path: testInfo.outputPath('calendar-completed-journey.png'),
    fullPage: true,
  });
  await page.screenshot({ path: testInfo.outputPath('calendar-lesson-details.png') });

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
  await page.getByLabel('Month', { exact: true }).fill(month);
  await page.getByLabel('Month', { exact: true }).press('Tab');
  await expect(lessonCard(page, lesson.id)).toContainText('2 players');
  const details: Locator = await selectCalendarLesson(page, lesson);
  await expect(details).toContainText(lesson.title);
  await expect(page.getByRole('button', { name: 'Add student', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Billing', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Attendance and moves', exact: true })).toHaveCount(
    0,
  );
  await expect(page.getByRole('button', { name: 'Lesson resources', exact: true })).toHaveCount(0);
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
