# Phase 5 dashboard design

The IncidentIQ workspace uses charcoal and navy surfaces, a mint accent, and an original SVG telemetry mark. The interface uses a system sans-serif stack, tabular data numerals, a compact navigation rail, and a persistent workspace header. Surface, border, text, status, spacing and radius tokens live in `frontend/src/style.css`. Warm orange indicates caution, red indicates faults or unavailable services, and mint indicates healthy or completed activity. Badges carry text as well as color.

## Routes and data sources

| Route | View | Primary integrations |
| --- | --- | --- |
| `/` | Infrastructure overview | Metrics, scores, service readiness, graph, incident archive and report history |
| `/monitoring?service=gateway` | Metrics, anomaly scores, logs and trace summaries | `/api/metrics`, `/api/anomalies/history`, `/api/logs` and `/api/traces` |
| `/topology?node=inventory` | React Flow graph, evidence edges and node inspection | `/api/rca/graph`, edge detail, anomaly status and correlated RCA |
| `/incidents` and `/incidents/:id` | Filterable queue and investigation detail | Phase 2 service incidents, Phase 3 correlated incidents, evidence and report history |
| `/investigator?incident={id}&report={id}` | Archived evidence workspace, actual LangGraph steps and printable report | Phase 3 archive and `/api/ai/incidents/{id}/reports`, `/api/ai/reports`, `/api/ai/provider` |
| `/laboratory` | Read-only demo observer and copyable terminal commands | `/api/system`, anomaly status, checkout logs, RCA and report history |
| `/evaluation` | Detection, RCA, retrieval and AI benchmark views | Evaluation APIs and versioned Phase 2 seed 42, Phase 3 seed 42 and Phase 4 authored-v1 snapshots |
| `/knowledge` | Runbook search and inspection | `/api/ai/knowledge/search` and catalog filter metadata |
| `/settings` | Connectivity, provider, retrieval, retention and environment | `/api/health`, `/api/system`, `/api/models`, metrics and provider status |

BrowserRouter supports direct links and browser history. Nginx falls back to the React shell on deep links. Two lightweight read additions feed the header and lab. `/api/health` aliases the existing health response. `/api/system` reports capability metadata and fetches bounded demo status from the fixed service allowlist. The internal service status contains only demo-enabled state, active state, and remaining time. It exposes no scenario identity or mutation method.

## Frontend architecture

The shell owns shared telemetry and environment polling. A typed fetch client starts each poll after the previous one settles, cancels on navigation, and preserves the previous response when an endpoint goes offline. Views report errors and offer a retry. Live metrics use the two-minute API window. Chart gaps show absent samples, with data units and UTC times at the axis. Keyboard arrow keys inspect chart samples. Tables scroll at narrow widths and use labelled headers. Timestamp elements show UTC with local time in the tooltip.

React Flow provides pan, zoom, fit and selection. Configured links appear dashed and are described separately from observed relationships. The detailed path view uses the actual archive and labels scores as heuristic. Investigator highlights are tied to saved evidence IDs. Printing uses the browser's print workflow, with an expanded source list in print styles.

In the independent browser failure, the canvas, controls and trace counts rendered while a node in the DOM stayed hidden. React Flow hides nodes without dimensions and needs handle bounds to render their edges. The controlled node builder recreated nodes without that geometry as initial layout and API responses were settling. Topology now supplies fixed card dimensions and left/right handle coordinates on every update. An initial fit runs when React Flow signals that its viewport is ready, and users can still zoom, pan and refit. The browser regression delays telemetry until the graph has rendered, then checks node visibility, both edges, selection, edge details and Fit View.

After the fix, Chrome passed five isolated topology repetitions and all 12 tests in the full suite. [Verification record](PROGRESS.md#phase-5-topology-follow-up)

Product dependencies are React Router, Lucide, and React Flow. Larger feature pages use lazy route chunks. Charts are original lightweight SVG components. Playwright is a development dependency.

## Limits

The UI shows the bounded windows and snapshots exposed by existing endpoints. Jaeger provides live span detail, so links can expire. Correlated incident archive entries preserve supporting spans and report citations. Retention counts are archive totals within the queried limit, rather than lifetime counts. Settings provide read-only configuration information. Provider readiness reflects its configuration and actual reports record whether inference executed. No CPU, memory, network or uptime estimates are generated.

See [the demo guide](DEMO_GUIDE.md) and [verification results](PROGRESS.md) for the tested workflow.

Service badges show the configured detector's current score state. The Overview counter counts active correlated incidents. Score polling, incident confirmation and recovery, and RCA grouping happen independently. A single sample can be anomalous before an incident opens, and a score can return to normal before recovery is confirmed. A stale detector feed is labelled unavailable.

## Browser captures

The local lab captures show [Overview](screenshots/overview.png), [mobile Overview](screenshots/overview-mobile.png), [Live Monitoring](screenshots/monitoring.png), [Service Topology](screenshots/topology.png), [AI Investigator](screenshots/investigator.png), and [Failure Laboratory](screenshots/laboratory.png). The images record different points in the demonstration.

## Versioned results and recorded preview

The Evaluation page defaults to the Phase 6 snapshot, with the earlier Phase 2–4 results available from the benchmark-version selector. The report list uses compact previews while the report-by-ID endpoint supplies verified details. The public replay is a separate application with its own entry point, visible recorded labels and no network access to the lab. [Deployment modes](DEPLOYMENT.md)


## Phase 7 recorded workspace

The public shell groups nine hash routes into operations, analysis and project navigation. Every route shows the amber recorded-mode banner. On narrower displays the sidebar opens from a labelled menu button and the page grids stack. The shared chart supports keyboard sample inspection and breaks series at missing observations. React Flow is loaded on demand. A labelled selection menu offers the same evidence detail as graph selection.

[Overview](screenshots/phase7/overview.jpg) · [Monitoring](screenshots/phase7/monitoring.jpg) · [Topology](screenshots/phase7/topology.jpg) · [Incidents](screenshots/phase7/incidents.jpg) · [AI Investigator](screenshots/phase7/investigator.jpg) · [Fault Laboratory](screenshots/phase7/lab.jpg) · [ML Evaluation](screenshots/phase7/evaluation.jpg) · [Knowledge Base](screenshots/phase7/knowledge.jpg) · [Settings](screenshots/phase7/settings.jpg)

[Mobile Overview](screenshots/phase7/overview-mobile.jpg) · [Mobile AI Investigator](screenshots/phase7/investigator-mobile.jpg)
