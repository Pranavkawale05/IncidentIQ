import { expect, test } from '@playwright/test';

test('recorded replay renders and operates without API requests', async ({ page }) => {
  const attempted: string[] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.port !== '4173' || url.pathname.startsWith('/api/') || request.method() !== 'GET') {
      attempted.push(request.url());
    }
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByText('Recorded lab replay', { exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Recorded investigation' })).toBeVisible();
  await page.getByRole('button', { name: 'Healthy workload' }).click();
  await expect(page.getByRole('button', { name: 'Healthy workload' })).toHaveAttribute('aria-pressed', 'true');
  await page.getByLabel('Metric').selectOption('p95_ms');
  await expect(page.getByRole('img', { name: /P95 latency in ms/ })).toBeVisible();
  await expect(page.getByRole('button', { name: /investigate|fault control|reset/i })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(attempted).toEqual([]);
});
