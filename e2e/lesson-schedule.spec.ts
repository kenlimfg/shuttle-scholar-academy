import {
  expect,
  test,
  type APIResponse,
  type ConsoleMessage,
  type Locator,
  type Page,
  type PlaywrightTestArgs,
  type Response,
  type Route,
} from '@playwright/test';

import { sampleOwner } from './helpers/accounts.js';

test.beforeEach(async ({ page }: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  const response: APIResponse = await page.request.post('/api/v1/auth/login', {
    data: sampleOwner,
  });
  expect(response.status()).toBe(200);
});

interface LessonResponse {
  readonly id: string;
  readonly title: string;
  readonly starts_at: string;
  readonly ends_at: string;
  readonly venue_name: string;
  readonly participant_count: number;
}

const calendarEndpoint: string = '**/api/v1/calendar*';
const expectedLesson: LessonResponse = {
  id: 'sample-lesson-001',
  title: 'Adult group',
  starts_at: '2026-12-05T01:00:00Z',
  ends_at: '2026-12-05T02:00:00Z',
  venue_name: 'Sample Sports Hall',
  participant_count: 6,
};

function isDecemberCalendarResponse(response: Response): boolean {
  const url: URL = new URL(response.url());
  return url.pathname === '/api/v1/calendar' && url.searchParams.get('month') === '2026-12';
}

async function selectDecember(page: Page): Promise<Response> {
  await page.locator('.month-options summary').click();
  const monthInput: Locator = page.getByLabel('Month', { exact: true });
  await expect(monthInput).toBeEnabled();
  const responsePromise: Promise<Response> = page.waitForResponse(isDecemberCalendarResponse);
  if ((await monthInput.inputValue()) === '2026-12') {
    await page.getByRole('button', { name: 'Refresh calendar', exact: true }).click();
  } else {
    await monthInput.fill('2026-12');
  }
  return responsePromise;
}

test('serves the production application and displays the API lesson in Singapore time', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  const browserErrors: string[] = [];
  const scriptResponses: Response[] = [];

  page.on('pageerror', (error: Error): void => {
    browserErrors.push(error.message);
  });
  page.on('console', (message: ConsoleMessage): void => {
    if (message.type() === 'error') browserErrors.push(message.text());
  });
  page.on('response', (response: Response): void => {
    if (response.request().resourceType() === 'script') scriptResponses.push(response);
  });

  const documentResponse: Response | null = await page.goto('/');
  const calendarResponse: Response = await selectDecember(page);

  expect(documentResponse?.status()).toBe(200);
  expect(calendarResponse.status()).toBe(200);
  expect(calendarResponse.headers()['content-type']).toContain('application/json');
  const listing: unknown = await calendarResponse.json();
  expect(listing).toMatchObject({
    month: '2026-12',
    data_mode: 'sample',
    business_timezone: 'Asia/Singapore',
    lessons: expect.arrayContaining([expect.objectContaining({ ...expectedLesson })]),
  });

  await expect(page.getByRole('heading', { name: 'Calendar', exact: true })).toBeVisible();
  await expect(page.getByText('Sample data', { exact: true })).toBeVisible();
  await expect(page.locator('#schedule-month')).toHaveValue('2026-12');
  await page.locator('button[data-date="2026-12-05"]').click();
  const dayLabel: RegExp = /^Saturday,? 5 December 2026$/;
  const popup: Locator = page.getByRole('region', { name: 'Selected day' });
  await expect(popup.getByRole('heading', { name: dayLabel })).toBeVisible();
  expect((await popup.innerText()).match(/Saturday,? 5 December 2026/g)).toHaveLength(1);
  const lesson: Locator = popup.getByRole('article', { name: expectedLesson.title });
  await expect(lesson).toBeVisible();
  await expect(lesson.getByText(expectedLesson.venue_name, { exact: false })).toBeVisible();
  await expect(lesson.getByText(`${expectedLesson.participant_count} students`)).toBeVisible();
  await expect(lesson.locator('time').filter({ hasText: /^9:00\s*am$/i })).toBeVisible();
  await expect(lesson.locator('time').filter({ hasText: /^10:00\s*am$/i })).toBeVisible();
  await expect(page.getByText('Singapore Standard Time', { exact: true })).toBeVisible();
  expect(await page.evaluate((): string => Intl.DateTimeFormat().resolvedOptions().timeZone)).toBe(
    'America/Los_Angeles',
  );

  expect(scriptResponses.length).toBeGreaterThan(0);
  scriptResponses.forEach((response: Response): void => {
    expect(response.status(), response.url()).toBe(200);
    expect(response.headers()['content-type'], response.url()).toMatch(/javascript/);
  });
  expect(browserErrors).toEqual([]);
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
});

test('recovers from a failed calendar request without changing the selected month', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await page.goto('/');
  expect((await selectDecember(page)).status()).toBe(200);
  await page.route(calendarEndpoint, (route: Route): Promise<void> =>
    route.fulfill({ status: 503, json: { detail: 'Temporarily unavailable' } }),
  );
  await page.locator('.month-options summary').click();
  await page.getByRole('button', { name: 'Refresh calendar', exact: true }).click();

  const errorMessage: Locator = page.getByRole('alert');
  await expect(errorMessage.getByRole('heading', { name: 'Unable to load lessons' })).toBeVisible();
  await expect(page.getByRole('article')).toHaveCount(0);

  await page.unroute(calendarEndpoint);
  const calendarResponsePromise: Promise<Response> = page.waitForResponse(
    isDecemberCalendarResponse,
  );
  await errorMessage.getByRole('button', { name: 'Retry', exact: true }).click();
  expect((await calendarResponsePromise).status()).toBe(200);

  await expect(page.locator('button[data-date="2026-12-05"]')).toContainText('1 lesson');
  await expect(errorMessage).toHaveCount(0);
});

test('shows an empty calendar month without leaking lessons from other months', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await page.goto('/');
  await page.locator('.month-options summary').click();
  await page.getByLabel('Month', { exact: true }).fill('2099-12');

  const day: Locator = page.locator('[data-date="2099-12-01"]');
  await expect(day).toHaveAccessibleName(/0 lessons/);
  await day.click();
  await expect(page.getByText('No lessons scheduled', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Add lesson', exact: true })).toBeVisible();
  await expect(page.getByRole('article')).toHaveCount(0);
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(page.locator('#schedule-month')).toHaveValue('2099-12');
});

test('opens the current Singapore month and allows selecting another month', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await page.goto('/');
  const currentMonth: string = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Singapore',
    year: 'numeric',
    month: '2-digit',
  }).format(new Date());
  await expect(page.locator('#schedule-month')).toHaveValue(currentMonth);
  expect((await selectDecember(page)).status()).toBe(200);
  await expect(page.locator('button[data-date="2026-12-05"]')).toContainText('1 lesson');
  await page.reload();
  await expect(page.locator('#schedule-month')).toHaveValue(currentMonth);
});
