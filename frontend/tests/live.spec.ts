import { expect, test, type Page } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import path from 'node:path';

const enabled = process.env.PHASE5_LIVE === '1';
const output = path.resolve(process.cwd(), '../docs/screenshots');
async function capture(page: Page, name: string) {
  const shots = process.env.PHASE5_SCREENSHOTS;
  if (shots !== '1' && !shots?.split(',').includes(name)) return;
  await mkdir(output, { recursive: true });
  await page.screenshot({ path: path.join(output, name + '.png'), fullPage: true, animations: 'disabled' });
}

test('all nine deployed routes render at desktop and mobile widths', async ({ page }) => {
  test.skip(!enabled, 'Set PHASE5_LIVE=1 to check the Compose deployment');
  const routes = [
    ['/', 'Infrastructure overview'], ['/monitoring?service=inventory', 'Live monitoring'],
    ['/topology', 'Service topology'], ['/incidents', 'Incidents'], ['/investigator', 'AI Investigator'],
    ['/laboratory', 'Failure laboratory'], ['/evaluation', 'ML & AI evaluation'],
    ['/knowledge', 'Knowledge base'], ['/settings', 'Settings'],
  ];
  for (const [url, heading] of routes) {
    await page.goto(url);
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
    await expect(page.getByText('Connected', { exact: true }).first()).toBeVisible();
  }
  await page.goto('/knowledge');
  await page.getByRole('textbox', { name: 'Search runbooks' }).fill('PostgreSQL database query failure');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.getByText('rb-postgres', { exact: false }).first()).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Retrieved excerpt' })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  for (const [url, heading] of routes) {
    await page.goto(url);
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  }
});

test('live UI observes the database fault, report and recovery', async ({ page, context, request }) => {
  test.skip(!enabled, 'Set PHASE5_LIVE=1 to run a bounded fault against the owned Compose demo');
  test.setTimeout(180_000);
  const read = async (url: string) => {
    const response = await request.get(url);
    return response.ok() ? response.json() : null;
  };
  await expect.poll(async () => {
    const result = await read('/api/anomalies/current');
    const environment = await read('/api/system');
    return environment?.demo_enabled === true && !result?.stale && result?.services.length === 3 &&
      Object.values(environment.lab).every((item: any) => item && !item.active) &&
      result.services.every((row: any) => row.scores.some((score: any) => score.method === 'threshold' && score.state === 'normal'));
  }, { timeout: 65000, intervals: [1000] }).toBe(true);
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Infrastructure overview' })).toBeVisible();
  await expect(page.getByText('Connected', { exact: true })).toBeVisible();
  await expect(page.locator('.stat').first()).toContainText('database');
  await expect(page.getByRole('table')).toContainText('Inventory');
  await capture(page, 'overview');
  await page.goto('/monitoring?service=inventory');
  await expect(page.getByRole('heading', { name: 'P95 latency' })).toBeVisible();
  await expect(page.locator('.chart svg').first()).toBeVisible();
  await capture(page, 'monitoring');
  await page.goto('/topology');
  await expect(page.locator('.react-flow__node')).toHaveCount(4);
  await page.locator('.react-flow__node').filter({ hasText: 'PostgreSQL' }).click();
  await capture(page, 'topology');
  await page.goto('/laboratory');
  await expect(page.locator('.lab-steps li').filter({ hasText: 'Healthy' })).toContainText('Observed');
  const headers = { 'X-IncidentIQ-Demo': '1' };
  const noBridge = await request.post('/api/system', { data: { scenario: 'database_query_error' } });
  expect(noBridge.status()).toBe(405);
  const denied = await request.post('http://127.0.0.1:8011/lab/fault', { headers: { ...headers, Origin: 'http://127.0.0.1:5173' }, data: { scenario: 'database_query_error', duration_seconds: 1 } });
  expect(denied.status()).toBe(403);
  const activated = await request.post('http://127.0.0.1:8011/lab/fault', { headers, data: { scenario: 'database_query_error', duration_seconds: 90 } });
  expect(activated.ok()).toBe(true);
  try {
    await expect(page.locator('.lab-steps li').filter({ hasText: 'Fault active' })).toContainText('Observed', { timeout: 18000 });
    await expect(page.locator('.lab-steps li').filter({ hasText: 'Anomaly detected' })).toContainText('Observed', { timeout: 35000 });
    const link = page.getByRole('link', { name: 'AI investigation', exact: true });
    await expect(link).toBeVisible({ timeout: 35000 });
    const href = await link.getAttribute('href');
    expect(href).toMatch(/incident=/);
    const investigation = await context.newPage();
    await investigation.goto(href!);
    await investigation.getByRole('button', { name: 'Investigate', exact: true }).click();
    await expect(investigation.getByRole('heading', { name: 'Executive summary' })).toBeVisible({ timeout: 55000 });
    await expect(investigation.getByText('PostgreSQL', { exact: true }).first()).toBeVisible();
    await expect(investigation.locator('.workflow .complete')).toHaveCount(8);
    await expect(investigation.getByLabel('Report version').locator('option:checked')).toContainText('completed');
    await capture(investigation, 'investigator');
    await investigation.emulateMedia({ media: 'print' });
    await expect(investigation.getByRole('heading', { name: 'Evidence citations' })).toBeVisible();
    await expect(page.locator('.lab-steps li').filter({ hasText: 'Report validated' })).toContainText('Observed', { timeout: 20000 });
    await capture(page, 'laboratory');
    await investigation.close();
  } finally {
    const reset = await request.post('http://127.0.0.1:8011/lab/reset', { headers });
    expect(reset.ok()).toBe(true);
  }
  await expect(page.locator('.lab-steps li').filter({ hasText: 'Recovered' })).toContainText('Observed', { timeout: 70000 });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Infrastructure overview' })).toBeVisible();
  await expect(page.getByRole('table')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await capture(page, 'overview-mobile');
});
