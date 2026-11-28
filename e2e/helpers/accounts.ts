import { expect, type Page } from '@playwright/test';

export interface AccountCredentials {
  readonly email: string;
  readonly password: string;
}

export const sampleOwner: AccountCredentials = {
  email: 'owner@example.com',
  password: 'Fictional-demo-only-2026!',
};

export async function signIn(
  page: Page,
  credentials: AccountCredentials = sampleOwner,
): Promise<void> {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Sign in', exact: true })).toBeVisible();
  await page.getByLabel('Email', { exact: true }).fill(credentials.email);
  await page.getByLabel('Password', { exact: true }).fill(credentials.password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Lesson schedule' })).toBeVisible();
}
