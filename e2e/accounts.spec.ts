import {
  expect,
  test,
  type APIResponse,
  type Locator,
  type PlaywrightTestArgs,
  type TestInfo,
} from '@playwright/test';

import { sampleOwner, signIn, type AccountCredentials } from './helpers/accounts.js';

test('requires sign-in and revokes the session on sign-out', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  const anonymousResponse: APIResponse = await page.request.get('/api/v1/lessons');
  expect(anonymousResponse.status()).toBe(401);
  await signIn(page);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Lesson schedule' })).toBeVisible();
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
  await page.getByRole('button', { name: 'Manage accounts', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Team accounts', exact: true })).toBeVisible();
  const form: Locator = page.locator('form').filter({ has: page.getByLabel('Display name') });
  await form.getByLabel('Display name', { exact: true }).fill('Sample Assistant');
  await form.getByLabel('Email', { exact: true }).fill(coach.email);
  await form.getByLabel('Account password', { exact: true }).fill(coach.password);
  await form.getByLabel('Role', { exact: true }).selectOption('coach');
  await form.getByRole('button', { name: 'Create account', exact: true }).click();
  await expect(page.getByText(coach.email, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await signIn(page, coach);
  await expect(page.getByRole('button', { name: 'Manage accounts', exact: true })).toHaveCount(0);
  const forbiddenResponse: APIResponse = await page.request.get('/api/v1/auth/users');
  expect(forbiddenResponse.status()).toBe(403);
});
