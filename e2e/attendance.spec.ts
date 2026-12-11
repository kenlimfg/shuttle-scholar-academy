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

import { signIn } from './helpers/accounts.js';
import {
  AttendanceStatus,
  BookingStatus,
  ParticipationKind,
  addLessonParticipant,
  attendanceFor,
  createAttendanceFixture,
  openAttendanceLesson,
  parseAttendanceRoster,
  prepareConfirmedMonth,
  readAttendanceRoster,
  saveAttendance,
  type AttendanceFixture,
  type AttendanceParticipant,
  type AttendanceRoster,
} from './helpers/attendance.js';
import { CatalogCollection, readCatalogRecord, sessionCsrfToken } from './helpers/catalog.js';
import { ResourceKind, readResourceDetails } from './helpers/lesson-resources.js';
import { ownerNavigationLabels } from './helpers/navigation.js';
import {
  BillingFrequency,
  PlanningScenario,
  createPlanningFixture,
  lessonsForSlot,
  participantFor,
  planningMonth,
  readMonthlyPlan,
  readPublishedLessons,
  type MonthlyPlan,
  type PlannedLesson,
  type PlanningFixture,
  type PlanningStudent,
  type PublishedLesson,
} from './helpers/planning.js';

test.beforeEach(async ({ page }: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await signIn(page);
});

async function expectAttendanceNavigation(page: Page, disabled: boolean): Promise<void> {
  const controls: Locator[] = ownerNavigationLabels.map((label: string): Locator =>
    page.getByRole('button', { name: label, exact: true }),
  );
  controls.push(
    page.getByLabel('Attendance month', { exact: true }),
    page.getByLabel('Lesson', { exact: true }),
  );
  for (const control of controls) {
    if (disabled) await expect(control).toBeDisabled();
    else await expect(control).toBeEnabled();
  }
}

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
}

test('adds a seventh ad hoc student and a priced trial, then persists and corrects attendance', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: AttendanceFixture = await createAttendanceFixture(page.request, testInfo);
  const month: string = planningMonth(testInfo, PlanningScenario.AttendanceLifecycle);
  const plan: MonthlyPlan = await prepareConfirmedMonth(page.request, month);
  const lesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  expect(lesson.participant_count).toBe(6);
  await openAttendanceLesson(page, month, lesson.id);

  const seventh: AttendanceRoster = await addLessonParticipant(
    page,
    lesson.id,
    fixture.adHocStudent,
    ParticipationKind.AdHoc,
    '72.50',
  );
  expect(attendanceFor(seventh, fixture.adHocStudent.id)).toMatchObject({
    kind: ParticipationKind.AdHoc,
    attendance_status: AttendanceStatus.Unmarked,
    booking_status: BookingStatus.Booked,
    fee_amount_minor: 7250,
    billing_frequency: BillingFrequency.AfterLesson,
  });
  expect(await readResourceDetails(page.request, lesson.id)).toMatchObject({
    lesson: { participant_count: 7 },
    capacity: expect.arrayContaining([
      expect.objectContaining({
        kind: ResourceKind.Court,
        required: 2,
        confirmed: 0,
        shortfall: 2,
      }),
      expect.objectContaining({
        kind: ResourceKind.Coach,
        required: 2,
        confirmed: 0,
        shortfall: 2,
      }),
    ]),
    assignments: [],
  });
  await expect(
    page.getByRole('region', { name: 'Saved lesson roster', exact: true }),
  ).toContainText('7 booked students');
  const resourceImpact: Locator = page.getByRole('region', {
    name: 'Saved resource impact',
    exact: true,
  });
  for (const kind of [ResourceKind.Court, ResourceKind.Coach]) {
    const capacity: Locator = resourceImpact.locator(`[aria-label="${kind} capacity"]`);
    for (const [label, value] of Object.entries({ Required: 2, Confirmed: 0, Shortfall: 2 })) {
      await expect(
        capacity.getByText(label, { exact: true }).locator('..').locator('dd'),
      ).toHaveText(String(value));
    }
  }
  await expect(resourceImpact).toContainText('availability is not verified');
  await expect(resourceImpact).toContainText('Estimated resource costs: SGD 0.00');
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, fixture.adHocStudent.id),
  ).toMatchObject({ recurring_slot_ids: [] });

  await page.getByRole('button', { name: 'Add participant', exact: true }).click();
  await page.getByLabel('Student', { exact: true }).selectOption(fixture.trialStudent.id);
  await page
    .getByLabel('Participation type', { exact: true })
    .selectOption(ParticipationKind.Trial);
  await expect(page.getByLabel('Fee (SGD)', { exact: true })).toHaveValue('');
  await expect(page.getByRole('button', { name: 'Save participant', exact: true })).toBeDisabled();
  await expectAttendanceNavigation(page, true);
  await page.getByRole('button', { name: 'Discard changes', exact: true }).click();
  const trial: AttendanceRoster = await addLessonParticipant(
    page,
    lesson.id,
    fixture.trialStudent,
    ParticipationKind.Trial,
    '0',
  );
  const trialParticipant: AttendanceParticipant = attendanceFor(trial, fixture.trialStudent.id);
  expect(trialParticipant).toMatchObject({
    kind: ParticipationKind.Trial,
    fee_amount_minor: 0,
    attendance_status: AttendanceStatus.Unmarked,
  });
  const trialArticle: Locator = page.getByRole('article', {
    name: `${fixture.trialStudent.name} attendance`,
    exact: true,
  });
  const attendance: Locator = trialArticle.getByLabel(
    `Attendance for ${fixture.trialStudent.name}`,
    {
      exact: true,
    },
  );
  await attendance.selectOption(AttendanceStatus.Present);
  await expectAttendanceNavigation(page, true);
  const present: AttendanceRoster = await saveAttendance(page, trialParticipant.id);
  expect(attendanceFor(present, fixture.trialStudent.id)).toMatchObject({
    attendance_status: AttendanceStatus.Present,
    fee_amount_minor: 0,
  });
  await expect(
    page.getByText('Attendance saved. Payment has not changed.', { exact: true }),
  ).toBeVisible();
  await expectAttendanceNavigation(page, false);
  await page.reload();
  await openAttendanceLesson(page, month, lesson.id);
  await expect(attendance).toHaveValue(AttendanceStatus.Present);
  await attendance.selectOption(AttendanceStatus.Absent);
  const corrected: AttendanceRoster = await saveAttendance(page, trialParticipant.id);
  expect(attendanceFor(corrected, fixture.trialStudent.id)).toMatchObject({
    attendance_status: AttendanceStatus.Absent,
    fee_amount_minor: 0,
    booking_status: BookingStatus.Booked,
  });
  await page.reload();
  await openAttendanceLesson(page, month, lesson.id);
  await expect(attendance).toHaveValue(AttendanceStatus.Absent);
  expect(await readAttendanceRoster(page.request, lesson.id)).toEqual(corrected);
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, fixture.trialStudent.id),
  ).toMatchObject({ recurring_slot_ids: [] });
  const published: readonly PublishedLesson[] = await readPublishedLessons(page.request);
  expect(
    published.find((candidate: PublishedLesson): boolean => candidate.id === lesson.id),
  ).toMatchObject({
    participant_count: 8,
  });
  await expectNoHorizontalOverflow(page);
});

test('moves one date into an excluded date in the next month and retains its original source', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const student: PlanningStudent = fixture.students[0];
  const sourceMonth: string = planningMonth(testInfo, PlanningScenario.AttendanceMoves);
  const targetMonth: string = `${sourceMonth.slice(0, 4)}-06`;
  const sourcePlan: MonthlyPlan = await prepareConfirmedMonth(page.request, sourceMonth);
  const targetPlan: MonthlyPlan = await prepareConfirmedMonth(page.request, targetMonth, {
    slotId: fixture.slot.id,
    studentId: student.id,
  });
  const sourceLesson: PlannedLesson = lessonsForSlot(sourcePlan, fixture.slot.id)[0];
  const targetLesson: PlannedLesson = lessonsForSlot(targetPlan, fixture.slot.id)[0];
  const original: AttendanceRoster = await readAttendanceRoster(page.request, sourceLesson.id);
  const sourceParticipant: AttendanceParticipant = attendanceFor(original, student.id);
  const excludedId: string = participantFor(targetLesson, student.id).id;
  expect(participantFor(targetLesson, student.id).included).toBe(false);
  await openAttendanceLesson(page, sourceMonth, sourceLesson.id);
  const sourceArticle: Locator = page.getByRole('article', {
    name: `${student.name} attendance`,
    exact: true,
  });
  await sourceArticle
    .getByLabel(`Attendance for ${student.name}`, { exact: true })
    .selectOption(AttendanceStatus.Absent);
  await saveAttendance(page, sourceParticipant.id);
  await expect(sourceArticle.getByRole('button', { name: 'Move student' })).toBeHidden();
  await sourceArticle.getByText('Booking details', { exact: true }).click();
  await sourceArticle.getByRole('button', { name: 'Move student', exact: true }).click();
  await expectAttendanceNavigation(page, true);
  const destinationPromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean => {
      const url: URL = new URL(response.url());
      return (
        url.pathname === '/api/v1/attendance-lessons' &&
        url.searchParams.get('month') === targetMonth
      );
    },
  );
  await page.getByLabel('Destination month', { exact: true }).fill(targetMonth);
  await page.getByLabel('Destination month', { exact: true }).press('Tab');
  expect((await destinationPromise).status()).toBe(200);
  const targetReadPromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/lessons/${targetLesson.id}/attendance`,
  );
  await page.getByLabel('Destination lesson', { exact: true }).selectOption(targetLesson.id);
  expect((await targetReadPromise).status()).toBe(200);
  await expectNoHorizontalOverflow(page);
  await page.screenshot({
    path: testInfo.outputPath('attendance-move-editor.png'),
    fullPage: true,
  });
  const movePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/participants/${sourceParticipant.id}/move` &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Save move', exact: true }).click();
  expect((await movePromise).status()).toBe(200);
  await expectAttendanceNavigation(page, false);
  await expect(sourceArticle).toContainText('Moved');
  const movedSource: AttendanceRoster = await readAttendanceRoster(page.request, sourceLesson.id);
  expect(attendanceFor(movedSource, student.id)).toMatchObject({
    id: sourceParticipant.id,
    booking_status: BookingStatus.Moved,
    attendance_status: AttendanceStatus.Absent,
    root_participant_id: sourceParticipant.id,
    moved_to_participant_id: excludedId,
    moved_to_lesson_id: targetLesson.id,
  });
  const movedTarget: AttendanceRoster = await readAttendanceRoster(page.request, targetLesson.id);
  expect(attendanceFor(movedTarget, student.id)).toMatchObject({
    id: excludedId,
    included: false,
    operational_added: true,
    effective_included: true,
    booking_status: BookingStatus.Booked,
    attendance_status: AttendanceStatus.Unmarked,
    root_participant_id: sourceParticipant.id,
    previous_participant_id: sourceParticipant.id,
    fee_amount_minor: 6500,
  });
  expect(movedTarget['history']).toEqual(
    expect.arrayContaining([
      expect.objectContaining({
        participant_id: sourceParticipant.id,
        lesson_id: sourceLesson.id,
        booking_status: BookingStatus.Moved,
        attendance_status: AttendanceStatus.Absent,
      }),
    ]),
  );
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, student.id),
  ).toMatchObject({
    recurring_slot_ids: [fixture.slot.id],
  });
  const unchangedPlan: MonthlyPlan = await readMonthlyPlan(page.request, targetMonth);
  expect(
    participantFor(lessonsForSlot(unchangedPlan, fixture.slot.id)[0], student.id).included,
  ).toBe(false);
  expect(await readResourceDetails(page.request, sourceLesson.id)).toMatchObject({
    lesson: { participant_count: 1 },
  });
  expect(await readResourceDetails(page.request, targetLesson.id)).toMatchObject({
    lesson: { participant_count: 2 },
  });
  await sourceArticle.getByRole('button', { name: 'Edit note', exact: true }).click();
  await sourceArticle
    .getByLabel('Attendance note', { exact: true })
    .fill('Original absence reviewed after the move.');
  const annotatedSource: AttendanceRoster = await saveAttendance(page, sourceParticipant.id);
  expect(attendanceFor(annotatedSource, student.id)).toMatchObject({
    attendance_status: AttendanceStatus.Absent,
    attendance_note: 'Original absence reviewed after the move.',
    booking_status: BookingStatus.Moved,
    moved_to_participant_id: excludedId,
  });
  expect(await readAttendanceRoster(page.request, targetLesson.id)).toEqual(movedTarget);
  await expect(sourceArticle.getByText('Move student', { exact: true })).toHaveCount(0);
  await page.reload();
  await openAttendanceLesson(page, targetMonth, targetLesson.id);
  const targetArticle: Locator = page.getByRole('article', {
    name: `${student.name} attendance`,
    exact: true,
  });
  await expect(targetArticle).toBeVisible();
  await expect(
    targetArticle.getByLabel(`Attendance for ${student.name}`, { exact: true }),
  ).toHaveValue(AttendanceStatus.Unmarked);
  await targetArticle.getByText(`Lesson history for ${student.name}`, { exact: true }).click();
  await expect(targetArticle.getByText('(original lesson)', { exact: true })).toBeVisible();
  await expect(targetArticle.locator('.history')).toContainText('Moved · Absent');
  await expectNoHorizontalOverflow(page);
  await page.screenshot({
    path: testInfo.outputPath('attendance-moved-history.png'),
    fullPage: true,
  });
});

test('keeps a stale attendance edit until reload and restores navigation after discard', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const month: string = planningMonth(testInfo, PlanningScenario.AttendanceConflict);
  const plan: MonthlyPlan = await prepareConfirmedMonth(page.request, month);
  const lesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  await openAttendanceLesson(page, month, lesson.id);
  const original: AttendanceRoster = await readAttendanceRoster(page.request, lesson.id);
  const localStudent: PlanningStudent = fixture.students[0];
  const remoteStudent: PlanningStudent = fixture.students[1];
  const localParticipant: AttendanceParticipant = attendanceFor(original, localStudent.id);
  const remoteParticipant: AttendanceParticipant = attendanceFor(original, remoteStudent.id);
  const localAttendance: Locator = page.getByLabel(`Attendance for ${localStudent.name}`, {
    exact: true,
  });
  const remoteAttendance: Locator = page.getByLabel(`Attendance for ${remoteStudent.name}`, {
    exact: true,
  });
  await localAttendance.selectOption(AttendanceStatus.Present);
  await expectAttendanceNavigation(page, true);
  const csrfToken: string = await sessionCsrfToken(page.request);
  const remoteResponse: APIResponse = await page.request.put(
    `/api/v1/participants/${remoteParticipant.id}/attendance`,
    {
      headers: { 'X-CSRF-Token': csrfToken },
      data: {
        version: original.version,
        attendance_status: AttendanceStatus.Absent,
        attendance_note: 'Recorded on another device',
      },
    },
  );
  expect(remoteResponse.status()).toBe(200);
  const remotePayload: unknown = await remoteResponse.json();
  const remote: AttendanceRoster = parseAttendanceRoster(remotePayload);
  const stalePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname ===
        `/api/v1/participants/${localParticipant.id}/attendance` &&
      response.request().method() === 'PUT',
  );
  await page.getByRole('button', { name: 'Save attendance', exact: true }).click();
  const stale: Response = await stalePromise;
  expect(stale.status()).toBe(409);
  const stalePayload: unknown = await stale.json();
  expect(stalePayload).toMatchObject({ code: 'stale_version' });
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(localAttendance).toHaveValue(AttendanceStatus.Present);
  await expect(remoteAttendance).toHaveValue(AttendanceStatus.Unmarked);
  await expect(page.getByRole('button', { name: 'Save attendance', exact: true })).toBeDisabled();
  expect(await readAttendanceRoster(page.request, lesson.id)).toEqual(remote);
  await expectNoHorizontalOverflow(page);
  await page.getByRole('button', { name: 'Discard and reload', exact: true }).click();
  await expect(localAttendance).toHaveValue(AttendanceStatus.Unmarked);
  await expect(remoteAttendance).toHaveValue(AttendanceStatus.Absent);
  await expectAttendanceNavigation(page, false);
  await localAttendance.selectOption(AttendanceStatus.Present);
  await expectAttendanceNavigation(page, true);
  await page.getByRole('button', { name: 'Discard changes', exact: true }).click();
  await expect(localAttendance).toHaveValue(AttendanceStatus.Unmarked);
  await expectAttendanceNavigation(page, false);
  await localAttendance.selectOption(AttendanceStatus.Present);
  const saved: AttendanceRoster = await saveAttendance(page, localParticipant.id);
  expect(saved.version).toBe(remote.version + 1);
  expect(attendanceFor(saved, localStudent.id).attendance_status).toBe(AttendanceStatus.Present);
  expect(attendanceFor(saved, remoteStudent.id).attendance_status).toBe(AttendanceStatus.Absent);
  await expectNoHorizontalOverflow(page);
});
