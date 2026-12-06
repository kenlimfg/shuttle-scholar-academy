import {
  expect,
  test,
  type Locator,
  type PlaywrightTestArgs,
  type Response,
  type TestInfo,
} from '@playwright/test';

import { signIn } from './helpers/accounts.js';
import {
  attendanceFor,
  openAttendanceLesson,
  prepareConfirmedMonth,
  readAttendanceRoster,
  type AttendanceRoster,
} from './helpers/attendance.js';
import { parseCatalogRecord, uniqueCatalogSuffix, type CatalogRecord } from './helpers/catalog.js';
import {
  createPlanningFixture,
  lessonsForSlot,
  planningMonth,
  PlanningScenario,
  type MonthlyPlan,
  type PlannedLesson,
  type PlanningFixture,
} from './helpers/planning.js';

test('custom participation names apply to existing bookings after an acknowledged rename', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  await signIn(page);
  const year: number =
    Number(planningMonth(testInfo, PlanningScenario.CalendarJourney).slice(0, 4)) + 40;
  const month: string = `${year}-05`;
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const plan: MonthlyPlan = await prepareConfirmedMonth(page.request, month, {
    slotId: fixture.slot.id,
    studentId: fixture.students[0].id,
  });
  const lesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  const name: string = `Guest player ${uniqueCatalogSuffix(testInfo)}`;
  await page.getByRole('button', { name: 'Resources', exact: true }).click();
  await page.getByRole('button', { name: 'Participation types', exact: true }).click();
  await page.getByRole('button', { name: 'Add participation type', exact: true }).click();
  await page.getByLabel('Participation type name', { exact: true }).fill(name);
  const creation: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === '/api/v1/participation-types' &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Save participation type', exact: true }).click();
  const created: Response = await creation;
  expect(created.status()).toBe(201);
  const payload: unknown = await created.json();
  const type: CatalogRecord = parseCatalogRecord(payload);

  await openAttendanceLesson(page, month, lesson.id);
  await page.getByRole('button', { name: 'Add participant', exact: true }).click();
  await page.getByLabel('Student', { exact: true }).selectOption(fixture.students[0].id);
  await page.getByLabel('Participation type', { exact: true }).selectOption(type.id);
  await page.getByLabel('Fee (SGD)', { exact: true }).fill('12');
  await page.getByRole('button', { name: 'Save participant', exact: true }).click();
  const participant: Locator = page.getByRole('article', {
    name: `${fixture.students[0].name} attendance`,
    exact: true,
  });
  await expect(participant).toContainText(name);

  await page.getByRole('button', { name: 'Resources', exact: true }).click();
  await page.getByRole('button', { name: 'Participation types', exact: true }).click();
  await page.getByRole('button', { name: `Edit ${name}`, exact: true }).click();
  const renamed: string = `Visiting player ${uniqueCatalogSuffix(testInfo)}`;
  await page.getByLabel('Participation type name', { exact: true }).fill(renamed);
  await page.getByRole('button', { name: 'Save participation type', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Confirm that the new name');
  await page.getByLabel('Use this name on all existing records', { exact: true }).check();
  await page.getByRole('button', { name: 'Save participation type', exact: true }).click();
  await expect(page.getByRole('status')).toContainText(`Saved ${renamed}.`);
  const roster: AttendanceRoster = await readAttendanceRoster(page.request, lesson.id);
  expect(attendanceFor(roster, fixture.students[0].id)).toMatchObject({
    participation_type_id: type.id,
    participation_type_name: renamed,
    fee_amount_minor: 1200,
    kind: 'ad_hoc',
  });
  await openAttendanceLesson(page, month, lesson.id);
  await expect(participant).toContainText(renamed);
});
