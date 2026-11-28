import {
  expect,
  test,
  type APIResponse,
  type ConsoleMessage,
  type Locator,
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

interface LessonListingResponse {
  readonly data_mode: 'sample';
  readonly business_timezone: string;
  readonly lessons: readonly LessonResponse[];
}

const lessonsEndpoint: string = '**/api/v1/lessons';
const expectedLesson: LessonResponse = {
  id: 'sample-lesson-001',
  title: 'Adult group',
  starts_at: '2026-12-05T01:00:00Z',
  ends_at: '2026-12-05T02:00:00Z',
  venue_name: 'Sample Sports Hall',
  participant_count: 6,
};
const expectedListing: LessonListingResponse = {
  data_mode: 'sample',
  business_timezone: 'Asia/Singapore',
  lessons: [expectedLesson],
};

function isLessonsResponse(response: Response): boolean {
  return new URL(response.url()).pathname === '/api/v1/lessons';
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

  const lessonsResponsePromise: Promise<Response> = page.waitForResponse(isLessonsResponse);
  const documentResponse: Response | null = await page.goto('/');
  const lessonsResponse: Response = await lessonsResponsePromise;

  expect(documentResponse?.status()).toBe(200);
  expect(lessonsResponse.status()).toBe(200);
  expect(lessonsResponse.headers()['content-type']).toContain('application/json');
  const listing: unknown = await lessonsResponse.json();
  expect(listing).toEqual({
    ...expectedListing,
    lessons: expect.arrayContaining([expectedLesson]),
  });

  await expect(page.getByRole('heading', { name: 'Lesson schedule', exact: true })).toBeVisible();
  await expect(page.getByText('Sample data', { exact: true })).toBeVisible();
  const lesson: Locator = page.getByRole('article', { name: expectedLesson.title });
  await expect(lesson).toBeVisible();
  await expect(lesson.getByText(expectedLesson.venue_name, { exact: true })).toBeVisible();
  await expect(lesson.getByText(`${expectedLesson.participant_count} players`)).toBeVisible();
  await expect(lesson).toContainText(/5\s+Dec(?:ember)?/);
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

test('recovers from a failed request when the coach retries', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await page.route(lessonsEndpoint, (route: Route): Promise<void> =>
    route.fulfill({ status: 503, json: { detail: 'Temporarily unavailable' } }),
  );
  await page.goto('/');

  const errorMessage: Locator = page.getByRole('alert');
  await expect(errorMessage.getByRole('heading', { name: 'Unable to load lessons' })).toBeVisible();
  await expect(page.getByRole('article')).toHaveCount(0);

  await page.unroute(lessonsEndpoint);
  const lessonsResponsePromise: Promise<Response> = page.waitForResponse(isLessonsResponse);
  await errorMessage.getByRole('button', { name: 'Retry', exact: true }).click();
  expect((await lessonsResponsePromise).status()).toBe(200);

  await expect(page.getByRole('article', { name: 'Adult group' })).toBeVisible();
  await expect(errorMessage).toHaveCount(0);
});

test('shows an empty schedule when the API returns no lessons', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await page.route(lessonsEndpoint, (route: Route): Promise<void> =>
    route.fulfill({
      json: { data_mode: 'sample', business_timezone: 'Asia/Singapore', lessons: [] },
    }),
  );
  await page.goto('/');

  await expect(
    page.getByRole('status').getByRole('heading', { name: 'No lessons scheduled' }),
  ).toBeVisible();
  await expect(page.getByRole('article')).toHaveCount(0);
  await expect(page.getByRole('alert')).toHaveCount(0);
});
