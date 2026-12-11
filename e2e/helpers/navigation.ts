import type { Locator, Page } from '@playwright/test';

export const ownerNavigationLabels: readonly string[] = [
  'Calendar',
  'Regular classes',
  'Settings',
  'More tools',
  'Sign out',
];

export async function openMoreDestination(page: Page, name: string): Promise<void> {
  const workspace: Locator = page.getByRole('navigation', { name: 'Workspace', exact: true });
  await workspace.getByRole('button', { name: 'More tools', exact: true }).click();
  await workspace.getByRole('button', { name, exact: true }).click();
}
