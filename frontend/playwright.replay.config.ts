import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './replay-tests',
  workers: 1,
  outputDir: './test-results/replay',
  use: {
    baseURL: 'http://127.0.0.1:4173',
    launchOptions: { executablePath: process.env.PHASE5_CHROME },
  },
});
