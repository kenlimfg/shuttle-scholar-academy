import {
  expect,
  test,
  type APIResponse,
  type Locator,
  type PlaywrightTestArgs,
  type Response,
  type TestInfo,
} from '@playwright/test';

import { sampleOwner, signIn, type AccountCredentials } from './helpers/accounts.js';
import { CatalogCollection, sessionCsrfToken } from './helpers/catalog.js';
import { openMoreDestination } from './helpers/navigation.js';

test('requires sign-in and revokes the session on sign-out', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  const anonymousResponse: APIResponse = await page.request.get('/api/v1/lessons');
  expect(anonymousResponse.status()).toBe(401);
  await signIn(page);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Calendar' })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Sign in', exact: true })).toBeVisible();
  const signedOutResponse: APIResponse = await page.request.get('/api/v1/lessons');
  expect(signedOutResponse.status()).toBe(401);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Sign in', exact: true })).toBeVisible();
});

test('does not expose the schedule after invalid credentials', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await page.goto('/');
  await page.getByLabel('Email', { exact: true }).fill(sampleOwner.email);
  await page.getByLabel('Password', { exact: true }).fill('Incorrect-demo-password!');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByRole('article')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Sign in', exact: true })).toBeVisible();
});

test('an owner can add a coach who cannot administer accounts', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  const coach: AccountCredentials = {
    email: `coach-${testInfo.project.name}-${testInfo.retry}@example.com`,
    password: 'Fictional-coach-only-2026!',
  };
  await signIn(page);
  await openMoreDestination(page, 'Manage accounts');
  await expect(page.getByRole('heading', { name: 'Team accounts', exact: true })).toBeVisible();
  const form: Locator = page.locator('form').filter({ has: page.getByLabel('Display name') });
  await form.getByLabel('Display name', { exact: true }).fill('Sample Assistant');
  await form.getByLabel('Email', { exact: true }).fill(coach.email);
  await form.getByLabel('Account password', { exact: true }).fill(coach.password);
  await form.getByLabel('Role', { exact: true }).selectOption('coach');
  const createdResponse: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === '/api/v1/auth/users' &&
      response.request().method() === 'POST',
  );
  await form.getByRole('button', { name: 'Create account', exact: true }).click();
  expect((await createdResponse).status()).toBe(201);
  await expect(page.getByText(coach.email, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Sign in', exact: true })).toBeVisible();
  await signIn(page, coach);
  await expect(page.getByRole('button', { name: 'More tools', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Manage accounts', exact: true })).toHaveCount(0);
  const forbiddenResponse: APIResponse = await page.request.get('/api/v1/auth/users');
  expect(forbiddenResponse.status()).toBe(403);
  await expect(page.getByRole('button', { name: 'Students', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Settings', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Regular classes', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Monthly planning', exact: true })).toHaveCount(0);
  const collections: readonly CatalogCollection[] = Object.values(CatalogCollection);
  const catalogResponses: APIResponse[] = await Promise.all(
    collections.map((collection: CatalogCollection): Promise<APIResponse> =>
      page.request.get(`/api/v1/${collection}`),
    ),
  );
  catalogResponses.forEach((response: APIResponse): void => {
    expect(response.status(), response.url()).toBe(403);
  });
  const csrfToken: string = await sessionCsrfToken(page.request);
  const forbiddenCreate: APIResponse = await page.request.post('/api/v1/venues', {
    headers: { 'X-CSRF-Token': csrfToken },
    data: {
      name: `Forbidden venue ${testInfo.project.name} ${testInfo.retry}`,
      address: '',
      notes: '',
      is_active: true,
    },
  });
  expect(forbiddenCreate.status()).toBe(403);
  const forbiddenPlan: APIResponse = await page.request.get('/api/v1/monthly-plans/2098-01');
  expect(forbiddenPlan.status()).toBe(403);
  const forbiddenGeneration: APIResponse = await page.request.post(
    '/api/v1/monthly-plans/2098-01/generate',
    {
      headers: { 'X-CSRF-Token': csrfToken },
      data: { version: null },
    },
  );
  expect(forbiddenGeneration.status()).toBe(403);
});
