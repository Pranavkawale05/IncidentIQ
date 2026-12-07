# IncidentIQ recruiter demonstration

## Start

From the repository root:

```sh
docker compose config -q
DEMO_MODE=true docker compose up --build -d
docker compose ps
```

Open [IncidentIQ](http://127.0.0.1:5173). Allow at least a few scrape intervals for the detection window to warm up. Model-assisted reporting is optional. Hybrid retrieval requires the local encoder already documented in [RAG setup](RAG_PIPELINE.md). Keyword search and deterministic investigation work without it.

## Demonstrate one full incident

1. **Overview.** Confirm the backend is connected and the three HTTP services report. Show the database as a distinct trace component. Explain that dashboard request, latency and error metrics come from Prometheus.
2. **Failure Laboratory.** Pick **Database query error** and select **Start observing**. Copy the activation command into the local terminal. Its 90-second duration is bounded. Leave this page open in one tab to watch each observed milestone.
3. **Live Monitoring.** Open the gateway view. Inspect the 5xx chart, the threshold score, and an errored request log. Follow a trace to Jaeger for detailed spans.
4. **Service Topology and Incidents.** Open the correlated incident. Follow the observed caller-to-dependency path and inspect an affected edge. Open the incident evidence and show how the database candidate differs from the upstream symptoms. A dashed line is a configured relationship awaiting traces.
5. **AI Investigator.** Open the same correlated incident and select **Investigate**. Show the saved workflow steps, execution mode, evidence references, manual runbook actions and recovery checks. Select an evidence chip to inspect its source. Use **Print / Save PDF** to save the report through the browser.
6. **Recovery.** Copy and run the reset command from the laboratory page. Wait for normal threshold observations and recovered service incidents. Regenerate the report to retain a recovery version while preserving the original. Stop the stack with `docker compose stop` when finished.

The laboratory is read-only in the browser. Its local status feed exposes presence and expiry but no route for activation or reset. Original CLI write routes retain their demo-mode gate, bounds, allowlists, required header and browser-Origin rejection. No AI tool can operate those routes.

## Browser acceptance

The automated suite runs against the Compose frontend. Install the locked frontend dependencies, then select the installed Chrome binary or leave `PHASE5_CHROME` unset to use Playwright Chromium.

```sh
cd frontend
npm ci
PHASE5_CHROME='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' npm test -- tests/dashboard.spec.ts
PHASE5_CHROME='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' PHASE5_LIVE=1 PHASE5_SCREENSHOTS=1 npm test -- tests/live.spec.ts
```

With no local browser binary, install Playwright Chromium explicitly using `npx playwright install chromium`. The live suite checks all nine deployed pages at desktop and mobile widths and searches the real knowledge API. It verifies that the read-only system endpoint rejects POST and that the original fault controller rejects an Origin-bearing activation. The fault workflow uses the bounded local CLI route without an Origin and resets it in cleanup. Run the suite separately from the Phase 1–4 smoke scripts so fault controls do not overlap. Set `PHASE5_SCREENSHOTS=1` to refresh all six captures or use a comma-separated list of screenshot names without extensions.

For manual acceptance, reload each route directly, use browser back and forward, open and dismiss mobile navigation by keyboard, inspect a chart sample and a topology edge, filter the incident queue, open an evidence chip and print a past report. Test keyword fallback by starting a lab without local embedding assets.

The December 7, 2026 Chrome run passed 12 tests. The live database demonstration reached a validated report and confirmed recovery after the reset. The deployed desktop and mobile route checks ran at 1440 and 390 CSS pixels. [Verification record](PROGRESS.md) · [Screenshots](UI_DESIGN.md#browser-captures)

## Replay when the live lab is unavailable

Build and preview the separate static replay using [the deployment guide](DEPLOYMENT.md). It presents real archived observations with distinct healthy, fault and recovery checkpoints and a sanitized read-only investigation. Use the [portfolio script](PORTFOLIO.md#three-minute-demo-script) when recording a short demonstration.
