import { expect, test, type APIResponse, type PlaywrightTestArgs } from '@playwright/test';

import { sampleOwner, signIn } from './helpers/accounts.js';

test('creates the first local owner account', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  const setupResponse: APIResponse = await page.request.get('/api/v1/auth/status');
  expect(setupResponse.status()).toBe(200);
  const setupStatus: unknown = await setupResponse.json();
  expect(setupStatus).toEqual({ data_mode: 'sample', setup_required: expect.any(Boolean) });
  const setupRequired: boolean =
    typeof setupStatus === 'object' &&
    setupStatus !== null &&
    'setup_required' in setupStatus &&
    setupStatus.setup_required === true;

  if (!setupRequired) {
    await signIn(page);
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Calendar' })).toBeVisible();
    await page.locator('.month-options > summary').click();
    await page.getByLabel('Month', { exact: true }).fill('2026-12');
    await page.getByLabel('Month', { exact: true }).press('Tab');
    await expect(page.locator('button[data-date="2026-12-05"]')).toContainText('1 lesson');
    return;
  }

  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Create your owner account' })).toBeVisible();
  await page.getByLabel('Business name', { exact: true }).fill('Sample Badminton Academy');
  await page.getByLabel('Your name', { exact: true }).fill('Sample Coach');
  await page.getByLabel('Email', { exact: true }).fill(sampleOwner.email);
  await page.getByLabel('Password', { exact: true }).fill(sampleOwner.password);
  await page.getByRole('button', { name: 'Create owner account', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Calendar' })).toBeVisible();
  await page.locator('.month-options > summary').click();
  await page.getByLabel('Month', { exact: true }).fill('2026-12');
  await page.getByLabel('Month', { exact: true }).press('Tab');
  await expect(page.locator('button[data-date="2026-12-05"]')).toContainText('1 lesson');
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Calendar' })).toBeVisible();
});
