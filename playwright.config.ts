import { defineConfig } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { resolve } from 'node:path';

const testServerPort: number = 18765;
const baseURL: string = `http://127.0.0.1:${testServerPort}`;
const dataDirectory: string = resolve('.cache', 'e2e', randomUUID());

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL,
    browserName: 'chromium',
    channel: process.env.PLAYWRIGHT_CHANNEL,
    timezoneId: 'America/Los_Angeles',
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'account-setup',
      testMatch: /auth\.setup\.ts/,
    },
    {
      name: 'desktop-chromium',
      testMatch: /.*\.spec\.ts/,
      dependencies: ['account-setup'],
      use: { viewport: { width: 1280, height: 900 } },
    },
    {
      name: 'mobile-chromium',
      testMatch: /.*\.spec\.ts/,
      dependencies: ['account-setup'],
      use: {
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
      },
    },
  ],
  webServer: {
    command: `node scripts/backend.mjs serve --port ${testServerPort}`,
    url: `${baseURL}/api/v1/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: { SHUTTLE_DATA_DIR: dataDirectory, SHUTTLE_DATA_MODE: 'sample' },
  },
});
