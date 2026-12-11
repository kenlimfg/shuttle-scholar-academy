import {
  expect,
  test,
  type APIResponse,
  type Locator,
  type PlaywrightTestArgs,
  type TestInfo,
} from '@playwright/test';
import { signIn } from './helpers/accounts.js';
import {
  billsForStudent,
  parseBillingMonth,
  prepareBillingMonth,
  readBillingMonth,
  type Bill,
} from './helpers/billing.js';
import { sessionCsrfToken } from './helpers/catalog.js';
import {
  createPlanningFixture,
  lessonsForSlot,
  type MonthlyPlan,
  type PlannedLesson,
  type PlanningFixture,
} from './helpers/planning.js';

test('paid advance notice frees the calendar place, leaves the receipt alone, and can be undone', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  await signIn(page);
  const index: number = testInfo.config.projects.findIndex(
    (project) => project.name === testInfo.project.name,
  );
  const month: string =
    2070 +
    index +
    (testInfo.retry + testInfo.repeatEachIndex * (testInfo.project.retries + 1)) *
      testInfo.config.projects.length +
    '-09';
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const plan: MonthlyPlan = await prepareBillingMonth(page.request, month, fixture);
  const lesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  const headers: Record<string, string> = { 'X-CSRF-Token': await sessionCsrfToken(page.request) };
  const generated: APIResponse = await page.request.post('/api/v1/billing/' + month + '/generate', {
    headers,
    data: {},
  });
  expect(generated.ok()).toBe(true);
  const bill: Bill = billsForStudent(
    parseBillingMonth(await generated.json()),
    fixture.students[0].id,
  )[0];
  const payment: APIResponse = await page.request.post('/api/v1/bills/' + bill.id + '/settle', {
    headers,
    data: { version: bill.version, request_key: 'calendar-notice-' + bill.id },
  });
  expect(payment.ok()).toBe(true);

  await page.locator('.month-options summary').click();
  await page.locator('#schedule-month').fill(month);
  await page.locator('button[data-date="' + lesson.local_date + '"]').click();
  await page.locator('#open-lesson-' + lesson.id).click();
  const roster: Locator = page.locator('app-calendar-roster');
  const student: Locator = roster.getByRole('article', {
    name: fixture.students[0].name,
    exact: true,
  });
  await student.getByRole('button', { name: "Can't attend" }).click();
  await expect(roster.getByRole('button', { name: 'Find a lesson this week' })).toBeVisible();
  await roster.getByRole('button', { name: 'Carry over to next month' }).click();
  await expect(student).toContainText('Not coming · Paid lesson carried forward');
  await expect(student.getByRole('button', { name: 'Present', exact: true })).toHaveCount(0);
  await roster.getByRole('button', { name: 'All Present' }).click();
  await expect(roster.getByRole('button', { name: 'Undo', exact: true })).toBeVisible();
  await expect(student).toContainText('Paid lesson carried forward');
  const savedBill: Bill = billsForStudent(
    await readBillingMonth(page.request, month),
    fixture.students[0].id,
  )[0];
  expect(savedBill.balance_minor).toBe(0);
  expect(savedBill.received_minor).toBe(bill.total_minor);
  expect(savedBill.receipts).toHaveLength(1);
  await student.getByRole('button', { name: 'Undo notice' }).click();
  await expect(student.getByRole('button', { name: 'Present', exact: true })).toHaveAttribute(
    'aria-pressed',
    'false',
  );
});
