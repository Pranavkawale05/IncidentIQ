import { expect, test, type Page } from '@playwright/test';

const id = '00000000-0000-4000-8000-000000000101';
const run = '00000000-0000-4000-8000-000000000102';
const stamp = new Date().toISOString();
const model = { primary: 'threshold', model_status: 'ready', model: { version: 'test-artifact' }, step_seconds: 5 };
const point = [{ timestamp: stamp, value: 1.25 }];
const graph = {
  nodes: ['gateway', 'orders', 'postgres'], node_kinds: { gateway: 'service', orders: 'service', postgres: 'database' }, collected_at: stamp,
  source_available: true, incomplete_traces: 1, sampled_traces: 8,
  edges: [{ source: 'gateway', target: 'orders', provenance: 'observed', requests: 8, errors: 1, propagated_errors: 1, p95_ms: 8.5, trace_ids: ['a'.repeat(32)] },
          { source: 'orders', target: 'postgres', provenance: 'configured', requests: null, errors: null, trace_ids: [] }],
};
const summary = { id, status: 'ranked', recovery_status: 'active', impacted_services: ['gateway'], incident_ids: [id], leading_candidate: 'gateway', investigated_at: stamp };
const cite = { id: 'trace:fixture', kind: 'trace', detail: 'Archived failure detail', trace_id: 'a'.repeat(32) };
const completed = {
  id: run, incident_id: id, version: 1, state: 'completed', steps: ['orchestration','metrics','logs','traces','graph_rca','knowledge','generation','verification'], elapsed_ms: 8, created_at: stamp,
  report: { execution_mode: 'deterministic', model: null, investigation_id: id, generated_at: stamp, summary: [{ id: 'cause', text: 'Archived gateway error.', references: [cite.id] }],
    probable_cause: 'gateway', evidence_quality: 'strong', provider_note: null, hypotheses: [], timeline: [], usage: null, propagation: [], affected_services: ['gateway'],
    history: [], retrieval: { mode: 'keyword', hits: [] }, recommendations: [], citations: [cite], supporting: [cite.id], contradictory: [], missing: [], limitations: [] },
};
async function mocked(page: Page, options?: { broken?: boolean; pause?: boolean; topologyRefresh?: Promise<void> }) {
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname;
    let body: unknown = [];
    if (path === '/api/health') body = { status: 'ok' };
    if (path === '/api/system') body = { environment: 'local', demo_enabled: false, lab: {}, knowledge: { ready: false, topics: ['database'] }, retention: {} };
    if (path === '/api/metrics') {
      if (options?.pause) await new Promise((resolve) => setTimeout(resolve, 600));
      if (options?.broken) return route.fulfill({ status: 503, json: { detail: 'Fixture telemetry unavailable' } });
      body = { sampled_at: stamp, window_seconds: 30, step_seconds: 5, services: [{ service: 'gateway', scrape_up: true, requests_per_second: point, p95_ms: [{ timestamp: stamp, value: null }], error_ratio: [{ timestamp: stamp, value: .125 }] }] };
    }
    if (path === '/api/anomalies/current') {
      body = { stale: true, services: [] };
      if (options?.topologyRefresh) {
        await options.topologyRefresh;
        body = { stale: false, services: [{ evidence: { service: 'gateway' }, scores: [{ method: 'threshold', state: 'normal' }] }] };
      }
    }
    if (path === '/api/models') body = model;
    if (path === '/api/rca/graph') body = graph;
    if (path === '/api/rca/graph/edges/gateway/orders') body = { edge: graph.edges[0], traces: [] };
    if (path === '/api/rca/incidents') body = [summary];
    if (path === '/api/rca/incidents/' + id) body = { ...summary, incidents: [], rankings: [], evidence: [] };
    if (path === '/api/incidents') body = [{ id, service: 'gateway', status: 'active', severity: 'high', detected_at: stamp }];
    if (path === '/api/ai/reports') body = [completed];
    if (path === '/api/ai/reports/' + run) body = completed;
    if (path === '/api/ai/provider') body = { mode: 'deterministic', configured: true, model: null };
    if (path === '/api/evaluations' || path === '/api/ai/evaluation') {
      return route.fulfill({ status: 404, json: { detail: 'No local evaluation artifact' } });
    }
    if (path === '/api/ai/knowledge/search') body = {
      requested: 'hybrid', mode: 'keyword', fallback: 'Fixture encoder unavailable', index_version: 'fixture-1',
      hits: [{ chunk_id: 'rb-postgres:1:0', score: 1, excerpt: 'Fixture excerpt', document: { id: 'rb-postgres', title: 'PostgreSQL runbook', version: '1', source: 'Fixture source', action: 'Review the query', recovery: 'Check for successful queries' } }],
    };
    await route.fulfill({ json: body });
  });
}

test('routes use browser history, reload and mobile navigation', async ({ page }) => {
  await mocked(page);
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Infrastructure overview' })).toBeVisible();
  await page.getByRole('link', { name: 'Live Monitoring', exact: true }).first().click();
  await expect(page).toHaveURL(/monitoring$/);
  await page.goBack();
  await expect(page).toHaveURL(/\/$/);
  await page.goForward();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Live monitoring', exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Open navigation' }).click();
  await page.getByRole('link', { name: 'Knowledge Base', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Knowledge base' })).toBeVisible();
});

test('API values render; missing values are not zero-filled', async ({ page }) => {
  await mocked(page, { pause: true });
  await page.goto('/');
  await expect(page.getByLabel('Loading data').first()).toBeVisible();
  await expect(page.locator('.stat-value').filter({ hasText: '1.25 req/s' })).toBeVisible();
  await expect(page.getByText('No samples for this view.').first()).toBeVisible();
  await expect(page.getByText('Connected', { exact: true })).toBeVisible();
});

test('backend errors and retry stay visible', async ({ page }) => {
  await mocked(page, { broken: true });
  await page.goto('/monitoring');
  await expect(page.getByText('Fixture telemetry unavailable').first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Retry' }).first()).toBeEnabled();
  await expect(page.getByText('Anomaly samples stale')).toBeVisible();
});

test('incident filtering uses service records and severity', async ({ page }) => {
  await mocked(page);
  await page.goto('/incidents');
  await expect(page.getByRole('link', { name: 'INC-00000000' })).toBeVisible();
  await page.getByLabel('Severity').selectOption('medium');
  await expect(page.getByText('No incidents match this view.')).toBeVisible();
  await page.getByLabel('Severity').selectOption('high');
  await expect(page.getByRole('link', { name: 'INC-00000000' })).toBeVisible();
  await page.getByLabel('Search incidents').fill('does not exist');
  await expect(page.getByText('No incidents match this view.')).toBeVisible();
});

test('topology selection, fit and edge details', async ({ page }) => {
  let releaseTelemetry!: () => void;
  const topologyRefresh = new Promise<void>((resolve) => { releaseTelemetry = resolve; });
  await mocked(page, { topologyRefresh });
  await page.goto('/topology');
  await expect(page.getByText('Configured fallback')).toBeVisible();
  const gateway = page.locator('.react-flow__node').filter({ hasText: 'Gateway' });
  try {
    await expect(gateway).toBeVisible();
    await expect(page.locator('.react-flow__edge')).toHaveCount(2);
  } finally {
    releaseTelemetry();
  }
  await expect(gateway.getByText('Reporting', { exact: true })).toBeVisible();
  await expect(page.locator('.react-flow__edge')).toHaveCount(2);
  await gateway.click();
  await expect(page).toHaveURL(/node=gateway/);
  await page.getByRole('button', { name: /Gateway.*Orders/ }).click();
  await expect(page.getByRole('heading', { name: 'Dependency details' })).toBeVisible();
  await expect(page.getByText('8.5 ms')).toBeVisible();
  await page.getByRole('button', { name: /fit view/i }).click();
  await expect(gateway).toBeInViewport();
});

test('AI reports retain actual execution label and inspect evidence', async ({ page }) => {
  await mocked(page);
  await page.goto('/investigator?incident=' + id + '&report=' + run);
  await expect(page.getByText('Archived gateway error.')).toBeVisible();
  await expect(page.getByText('Deterministic', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'trace · fixture' }).first().click();
  await expect(page.getByRole('region', { name: 'Selected evidence' })).toContainText('Archived failure detail');
  await expect(page.getByRole('button', { name: 'Print / Save PDF' })).toBeEnabled();
});

test('retrieval fallback exposes citations and actual mode', async ({ page }) => {
  await mocked(page);
  await page.goto('/knowledge');
  await page.getByRole('textbox', { name: 'Search runbooks' }).fill('postgres');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.getByText('Fixture encoder unavailable')).toBeVisible();
  await expect(page.getByText('Fixture excerpt')).toBeVisible();
  await expect(page.getByText('rb-postgres:1:0')).toBeVisible();
});

test('laboratory offers read-only observation and terminal controls', async ({ page }) => {
  await mocked(page);
  await page.goto('/laboratory');
  await expect(page.getByText('Read-only browser observer.', { exact: false })).toBeVisible();
  await expect(page.locator('pre').filter({ hasText: 'database_query_error' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Activate fault' })).toHaveCount(0);
});

test('current detector scores do not masquerade as correlated incidents', async ({ page }) => {
  await mocked(page);
  await page.route('**/api/anomalies/current', (route) => route.fulfill({ json: { stale: false, services: [
    { evidence: { service: 'gateway' }, scores: [{ method: 'threshold', state: 'normal' }, { method: 'ewma', state: 'anomalous' }] },
  ] } }));
  await page.route('**/api/models', (route) => route.fulfill({ json: { ...model, primary: 'ewma' } }));
  await page.route('**/api/rca/incidents?status=active&*', (route) => route.fulfill({ json: [] }));
  await page.goto('/');
  await expect(page.getByRole('row', { name: /Gateway/ })).toContainText('Anomalous');
  const count = page.locator('.stat').filter({ hasText: 'Active correlated incidents' });
  await expect(count.locator('.stat-value')).toHaveText('0');
});

test('evaluation shows labelled measured snapshots across all tabs', async ({ page }) => {
  await mocked(page);
  await page.goto('/evaluation');
  await expect(page.getByRole('heading', { name: 'Held-out anomaly detection' })).toBeVisible();
  await expect(page.getByRole('rowheader', { name: 'Selected Isolation Forest' })).toBeVisible();
  await page.getByLabel('Benchmark version').selectOption('legacy');
  await expect(page.getByText('Phase 2 seed 42 snapshot')).toBeVisible();
  await page.getByRole('button', { name: 'Root cause analysis' }).click();
  await expect(page.getByRole('heading', { name: 'Held-out scenarios' })).toBeVisible();
  await page.getByRole('button', { name: 'Retrieval', exact: true }).click();
  await expect(page.getByRole('columnheader', { name: 'Recall@3' })).toBeVisible();
  await page.getByRole('button', { name: 'Investigation', exact: true }).click();
  await expect(page.getByRole('columnheader', { name: 'Input tokens' })).toBeVisible();
});
