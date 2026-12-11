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
import { generateCharges, openBillingMonth, prepareBillingMonth } from './helpers/billing.js';
import { openMoreDestination } from './helpers/navigation.js';
import {
  createPlanningFixture,
  lessonsForSlot,
  type MonthlyPlan,
  type PlannedLesson,
  type PlanningFixture,
} from './helpers/planning.js';

test.beforeEach(async ({ page }: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await signIn(page);
});

async function openFigures(page: Page, month: string): Promise<void> {
  await openMoreDestination(page, 'Figures');
  await expect(
    page.getByRole('heading', { name: 'Lesson and period figures', exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel('Month', { exact: true })).toBeEnabled();
  const responsePromise: Promise<Response> = page.waitForResponse((response: Response): boolean => {
    const url: URL = new URL(response.url());
    return url.pathname === '/api/v1/reports' && url.searchParams.get('month') === month;
  });
  await page.getByLabel('Month', { exact: true }).fill(month);
  await page.getByLabel('Month', { exact: true }).press('Tab');
  expect((await responsePromise).status()).toBe(200);
}

async function saveExpense(
  page: Page,
  description: string,
  amount: string,
  lessonId?: string,
): Promise<void> {
  await page.getByRole('button', { name: 'Add expense', exact: true }).click();
  await page.getByLabel('Expense description', { exact: true }).fill(description);
  await page.getByLabel('Expense amount', { exact: true }).fill(amount);
  if (lessonId) await page.getByLabel('Assign expense to', { exact: true }).selectOption(lessonId);
  await expect(page.getByRole('button', { name: 'More tools', exact: true })).toBeDisabled();
  const saved: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === '/api/v1/expenses' &&
      response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Save expense', exact: true }).click();
  expect((await saved).status()).toBe(201);
  await expect(page.getByRole('button', { name: 'Add expense', exact: true })).toBeEnabled();
}

function figureValue(card: Locator, label: string): Locator {
  return card
    .locator('dl > div')
    .filter({ has: card.page().getByText(label, { exact: true }) })
    .locator('dd');
}

test('keeps monthly expenses separate from lesson estimates and retains expense reversals', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const baseYear: number = testInfo.project.name.startsWith('mobile') ? 2038 : 2037;
  const year: number = baseYear + (testInfo.retry + testInfo.repeatEachIndex) * 2;
  const month: string = `${year}-01`;
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const plan: MonthlyPlan = await prepareBillingMonth(page.request, month, fixture);
  const lesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  await openBillingMonth(page, month);
  await generateCharges(page, month);
  await openFigures(page, month);
  const summary: Locator = page.getByRole('article', { name: 'SGD monthly figures', exact: true });
  const lessonCard: Locator = page.locator(`[data-lesson-id="${lesson.id}"]`);
  await expect(figureValue(summary, 'Attributable lesson income')).toHaveText('SGD 520.00');
  await expect(figureValue(summary, "Outstanding fees on this month's bills")).toHaveText(
    'SGD 520.00',
  );
  await expect(figureValue(summary, 'Cash received this month')).toHaveText('SGD 0.00');
  await expect(figureValue(lessonCard, 'Estimated profit')).toHaveText('SGD 130.00');
  await saveExpense(page, 'Fictional shuttlecocks', '20');
  await expect(figureValue(summary, 'Estimated monthly profit')).toHaveText('SGD 500.00');
  await expect(figureValue(lessonCard, 'Estimated profit')).toHaveText('SGD 130.00');
  await saveExpense(page, 'Fictional owner coaching', '10', lesson.id);
  await expect(figureValue(summary, 'Estimated monthly profit')).toHaveText('SGD 490.00');
  await expect(figureValue(lessonCard, 'Estimated profit')).toHaveText('SGD 120.00');

  const expense: Locator = page
    .locator('.expense-list li')
    .filter({ hasText: 'Fictional shuttlecocks' });
  await expense.getByRole('button', { name: 'Edit expense', exact: true }).click();
  await page.getByLabel('Expense amount', { exact: true }).fill('25');
  await page.getByRole('button', { name: 'Save expense', exact: true }).click();
  await expect(figureValue(summary, 'Estimated monthly profit')).toHaveText('SGD 485.00');
  await expense.getByRole('button', { name: 'Reverse expense', exact: true }).click();
  await expect(expense).toContainText('Reversed · retained for history');
  await expect(figureValue(summary, 'Estimated monthly profit')).toHaveText('SGD 510.00');
  await expect(figureValue(lessonCard, 'Estimated profit')).toHaveText('SGD 120.00');
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
  await page.screenshot({ path: testInfo.outputPath('period-figures.png'), fullPage: true });
  const response: APIResponse = await page.request.get(`/api/v1/reports?month=${month}`);
  expect(response.status()).toBe(200);
  const payload: unknown = await response.json();
  expect(payload).toMatchObject({
    totals: expect.arrayContaining([
      expect.objectContaining({
        currency: 'SGD',
        attributable_income_minor: 52000,
        general_expense_minor: 0,
        manual_lesson_cost_minor: 1000,
        estimated_profit_minor: 51000,
      }),
    ]),
  });
});
