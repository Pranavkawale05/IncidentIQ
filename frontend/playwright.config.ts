import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 120_000,
  outputDir: './test-results',
  use: {
    baseURL: process.env.PHASE5_URL ?? 'http://127.0.0.1:5173',
    viewport: { width: 1440, height: 1000 },
    launchOptions: { executablePath: process.env.PHASE5_CHROME },
    screenshot: 'only-on-failure',
  },
});
