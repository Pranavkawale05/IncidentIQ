import { expect, test, type Page } from '@playwright/test';

const unexpected = new WeakMap<Page, string[]>();

test.beforeEach(({ page }) => {
  const issues: string[] = [];
  unexpected.set(page, issues);
  page.on('console', event => {
    if (event.type() === 'error') issues.push(`${event.text()} (${event.location().url})`);
  });
  page.on('pageerror', error => issues.push(error.message));
  page.on('websocket', socket => issues.push(socket.url()));
  page.on('requestfailed', request => issues.push(request.url()));
  page.on('response', response => { if (response.status() >= 400) issues.push(response.url()); });
  page.on('request', request => {
    const url = new URL(request.url());
    if (url.origin !== 'http://127.0.0.1:4173' ||
        !/^\/(?:IncidentIQ\/)?(?:assets\/[\w.-]+\.(?:js|css))?$/.test(url.pathname) ||
        request.method() !== 'GET') issues.push(request.url());
  });
});

test.afterEach(({ page }) => {
  expect(unexpected.get(page)).toEqual([]);
});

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

const routes = [
  ['', 'IncidentIQ', 'overview'], ['monitoring', 'Monitoring', 'monitoring'],
  ['topology', 'Service Topology', 'topology'], ['incidents', 'Incidents', 'incidents'],
  ['investigator', 'AI Investigator', 'investigator'], ['lab', 'Fault Laboratory', 'lab'],
  ['evaluation', 'ML Evaluation', 'evaluation'], ['knowledge', 'Knowledge Base', 'knowledge'],
  ['settings', 'Settings', 'settings'],
] as const;

for (const width of [1440, 1024, 390]) {
  test(`all routes load and refresh with production CSP under /IncidentIQ/ at ${width}px`, async ({ page }) => {
    const requests: string[] = [];
    page.on('request', request => {
      const url = new URL(request.url());
      if (!url.pathname.startsWith('/IncidentIQ/')) requests.push(request.url());
    });
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1000 });
    for (const [path, heading, file] of routes) {
      await page.goto(`/IncidentIQ/#/${path}`);
      await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
      await expect(page.getByText('RECORDED DEMO — NOT LIVE', { exact: true })).toBeVisible();
      await page.reload();
      await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      if (process.env.PHASE7_SCREENSHOTS && (width === 1440 || width === 390 && ['', 'investigator'].includes(path))) {
        if (path === 'investigator') await page.getByRole('button', { name: 'Inspect evidence E-01' }).click();
        if (path === 'lab') await page.getByRole('button', { name: 'View recovery' }).click();
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.screenshot({ path: `../docs/screenshots/phase7/${file}${width === 390 ? '-mobile' : ''}.jpg`,
          type: 'jpeg', quality: 84, fullPage: true, animations: 'disabled' });
      }
    }
    expect(requests).toEqual([]);
    const csp = await page.locator('meta[http-equiv="Content-Security-Policy"]').getAttribute('content');
    expect(csp).toContain("connect-src 'none'");
    expect(csp).toContain("default-src 'none'");
    expect(csp).toContain("style-src-elem 'self'");
    expect(csp).not.toMatch(/unsafe-eval|blob:|https?:/);
  });
}

test('keyboard, mobile navigation, browser history and guided demo', async ({ page }) => {
  await page.goto('/IncidentIQ/#/');
  const nav = page.getByRole('navigation', { name: 'Dashboard' });
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: 'Skip to dashboard content' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('main')).toBeFocused();
  await nav.getByRole('link', { name: 'Monitoring' }).click();
  await nav.getByRole('link', { name: 'Incidents' }).click();
  await page.goBack();
  await expect(page.getByRole('heading', { name: 'Monitoring', exact: true })).toBeVisible();
  await page.goForward();
  await expect(page.getByRole('heading', { name: 'Incidents', exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Open menu' }).click();
  await expect(nav).toBeVisible();
  await nav.getByRole('link', { name: 'Overview' }).click();
  await expect(nav).not.toBeVisible();
  const start = page.getByRole('button', { name: 'Explore guided demo' });
  await start.click();
  const tour = page.getByRole('region', { name: 'Guided demo' });
  await expect(tour.getByText('Step 1 of 7', { exact: false })).toBeVisible();
  await tour.getByRole('link', { name: 'Open step' }).click();
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
  for (const [, heading] of [routes[1], routes[5], routes[2], routes[3], routes[4], routes[6]]) {
    await tour.getByRole('button', { name: 'Next' }).click();
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
  }
  await tour.getByRole('button', { name: 'Previous' }).click();
  await expect(page.getByRole('heading', { name: 'AI Investigator', exact: true })).toBeVisible();
  await tour.getByRole('button', { name: 'Exit tour' }).click();
  await expect(tour).toHaveCount(0);
  await page.getByRole('button', { name: 'Open menu' }).click();
  await nav.getByRole('link', { name: 'Overview' }).click();
  await start.click();
  await expect(tour.getByText('Step 1 of 7', { exact: false })).toBeVisible();
});

test('scenario, telemetry masks, chart interaction and timestamp playback', async ({ page }) => {
  await page.goto('/IncidentIQ/#/monitoring');
  await page.getByLabel('Recorded scenario').selectOption('gateway_error');
  await expect(page.getByText(/test-05 · steady workload/)).toBeVisible();
  await page.getByRole('button', { name: 'Fault window' }).click();
  await page.getByLabel('Show benchmark telemetry mask').check();
  await page.getByRole('combobox', { name: 'Service', exact: true }).selectOption('inventory');
  await expect(page.getByText(/2 missing/)).toBeVisible();
  const chart = page.getByRole('img', { name: /HTTP 5xx rate in %/ });
  await chart.focus();
  await chart.press('ArrowLeft');
  await expect(page.getByRole('status')).toContainText('UTC');
  await page.getByRole('combobox', { name: 'Service', exact: true }).selectOption('postgres');
  await expect(page.getByText(/no independent HTTP metrics/)).toBeVisible();
  await page.getByRole('link', { name: 'Fault Laboratory' }).click();
  await page.getByRole('button', { name: 'Replay fault' }).click();
  const scrub = page.getByRole('slider', { name: 'Recording position' });
  await expect(scrub).toHaveAttribute('aria-valuetext', /Fault window/);
  await page.getByRole('button', { name: 'Resume' }).click();
  const initial = await scrub.inputValue();
  await expect.poll(async () => Number(await scrub.inputValue())).toBeGreaterThan(Number(initial));
  await page.getByRole('button', { name: 'Pause' }).click();
  const paused = await scrub.inputValue();
  await scrub.press('ArrowRight');
  await expect.poll(async () => Number(await scrub.inputValue())).toBeGreaterThan(Number(paused));
  await page.getByRole('button', { name: 'View recovery' }).click();
  await expect(scrub).toHaveAttribute('aria-valuetext', /Recovery/);
  await page.getByRole('button', { name: 'Reset playback' }).click();
  await expect(scrub).toHaveValue('0');
  await page.getByLabel('Recorded scenario').selectOption('healthy');
  await expect(page.getByRole('button', { name: 'Replay fault' })).toHaveCount(0);
});

test('topology, incident details, evidence and runbook search', async ({ page }) => {
  await page.goto('/IncidentIQ/#/topology');
  await page.getByRole('button', { name: 'Fit View' }).click();
  await page.getByLabel('Inspect node or edge').selectOption('orders/inventory');
  await expect(page.getByRole('heading', { name: 'Orders → Inventory' })).toBeVisible();
  await expect(page.getByText(/sampled calls.*slow-chain/)).toBeVisible();
  await page.locator('.react-flow__node[data-id="gateway"]').click();
  await expect(page.getByRole('heading', { name: 'Gateway', exact: true })).toBeVisible();
  await page.locator('.react-flow__edge[data-id="orders/inventory"] .react-flow__edge-interaction').dispatchEvent('click');
  await expect(page.getByRole('heading', { name: 'Orders → Inventory' })).toBeVisible();
  await page.getByRole('link', { name: 'Incidents', exact: true }).click();
  await page.getByLabel('Filter by service').selectOption('orders');
  await expect(page.getByText('INC-07-', { exact: false }).first()).toContainText('Orders');
  await page.getByLabel('Recorded state').selectOption('recovered');
  await expect(page.getByText('No incidents match these filters.')).toBeVisible();
  await page.getByLabel('Recorded state').selectOption('active');
  await page.getByLabel('Search incidents').fill('INC-07');
  await expect(page.getByText('Unavailable in the archived snapshot')).toBeVisible();
  await page.getByRole('link', { name: 'Open recorded investigation' }).click();
  await page.getByRole('button', { name: 'Replay recorded workflow' }).click();
  await page.getByRole('button', { name: 'Next recorded step' }).click();
  await expect(page.getByRole('status')).toContainText('Step 2 of 8');
  await page.getByRole('button', { name: 'graph_rca', exact: true }).click();
  await expect(page.getByText(/persisted candidate rankings/)).toBeVisible();
  await page.getByRole('button', { name: 'Inspect evidence E-01' }).first().click();
  await expect(page.getByText(/Local-origin attribute present/)).toBeVisible();
  await page.getByRole('link', { name: 'Read runbook' }).first().click();
  await page.getByLabel('Search runbooks').fill('postgresql database');
  await page.getByRole('button', { name: /PostgreSQL database query failures/ }).click();
  await expect(page.getByRole('heading', { name: 'PostgreSQL database query failures' })).toBeVisible();
  await page.getByLabel('Runbook scope').selectOption('orders');
  await expect(page.getByText('No runbooks match this search.')).toBeVisible();
});

test('scientific summaries match the Phase 6 source scope', async ({ page }) => {
  await page.goto('/IncidentIQ/#/evaluation');
  await expect(page.getByText('816 retained observations · 16 independent runs')).toBeVisible();
  await expect(page.getByRole('row', { name: /Original Isolation Forest.*83.3%.*0\/5/ })).toBeVisible();
  await expect(page.getByRole('row', { name: /Selected Isolation Forest.*63.9%.*16.7%.*5\/5/ })).toBeVisible();
  await expect(page.getByRole('row', { name: /Without traces.*0\/10.*100.0%/ })).toBeVisible();
  await expect(page.getByRole('row', { name: /Robust metric ranking.*16\/25.*24\/25.*0.795/ })).toBeVisible();
  await expect(page.getByRole('row', { name: /MiniLM.*70.2%/ })).toBeVisible();
  await expect(page.getByRole('row', { name: /Ollama-configured.*196\/196.*38\/38.*8.*2.64 s/ })).toBeVisible();
  await expect(page.getByText(/97.0% smaller report-history response/)).toBeVisible();
});
