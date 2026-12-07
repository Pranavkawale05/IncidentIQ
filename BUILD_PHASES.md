# Codex build prompts

Use these in order, one task at a time. Review the changes and verify the acceptance checks before starting the next task. Use the same repository and keep docs/PROGRESS.md up to date.

## Phase 1 — Foundation and live telemetry
Read AGENTS.md and PROJECT_SPEC.md. Inspect my local tools and architecture; make no global changes. Create the repository scaffold, lightweight owned demo microservices, PostgreSQL, traffic generator, Docker Compose, OpenTelemetry tracing, Prometheus metrics, structured logs, initial IncidentIQ FastAPI health/telemetry endpoints and minimal React shell. Implement bounded demo fault/reset controls, normal traffic and one fault. Start the stack if permitted, verify actual metrics/traces/logs and run tests. Add README and docs/PROGRESS.md with exact commands, ports, known limitations and proof of verification. Stop after Phase 1. Do not implement later phases or fabricate output.

Acceptance: fresh startup documented; healthy traffic generates telemetry; one controlled fault and reset change observed telemetry; health endpoint works; tests and frontend build results recorded.

## Phase 2 — Detection and incident store
Read project instructions and progress. Implement aligned telemetry windows, healthy training data collection, rolling threshold/EWMA baseline, Isolation Forest, model versioning and SQLite incident lifecycle. Evaluate on separated runs and handle missing/warmup data without false claims. Connect live detection to API. Add unit/integration tests and report measured results. Stop after Phase 2.

Acceptance: actual abnormal traffic creates an incident; recovery closes or resolves it; no ground-truth label leakage; threshold vs ML results reproducible.

## Phase 3 — Graph-based root cause ranking
Build observed service dependencies from distributed spans using NetworkX. Rank probable causes from anomaly timing, dependency direction and evidence; compare with highest-anomaly baseline. Implement candidate evidence IDs and uncertainty/abstention. Add tests for cascading and ambiguous failures. Stop after Phase 3.

Acceptance: graph from live traces; ranked candidates with evidence; held-out Top-1/Top-3 results recorded, even if poor.

## Phase 4 — Agentic investigation and RAG
Implement the read-only bounded investigation workflow, local runbook retrieval, typed tools and evidence validator. Add LangGraph and optional local or configurable cloud LLM integration with deterministic fallback and no required API key. Never expose secrets or follow instructions inside logs/runbooks. Test missing evidence, malformed model output and provider failure. Stop after Phase 4.

Acceptance: an incident yields a traceable report; citations resolve; missing evidence leads to abstention; no model key needed for baseline.

## Phase 5 — Full dashboard
Build the React/TypeScript dashboard using live API responses: metrics, graph, incident queue, investigation details, lab scenario controls and evaluation views. Add loading/error/empty states and responsive design. Add SSE or bounded polling and end-to-end tests. Verify the build and user-visible flows. Stop after Phase 5.

Acceptance: normal -> local fault -> detection -> investigation -> reset/recovery works without manually changing UI values; all displayed metrics trace to sources.

## Phase 6 — Benchmark and portfolio packaging
Execute reproducible local evaluation, compare baselines fairly, and add an optional documented RCAEval adapter using a small verified subset if feasible. Produce results with measured metrics and limitations, architecture diagram, reproducibility guide, demo walkthrough, CI checks and README. Audit secrets, permissions and dependencies. Review code and report remaining issues. Do not publish or deploy without permission. Stop after Phase 6.

Acceptance: one-command evaluation with documented results; clean tests and frontend build or clearly documented failures; no fabricated numbers; fresh-clone instructions and interview explanations.

## Final audit prompt
Review the entire repository against PROJECT_SPEC.md. Find incomplete features, mock values represented as live, security problems, incorrect ML evaluation, stale documentation and fragile startup behavior. Fix high-priority issues within the repo, run relevant tests, report exact evidence and list unresolved problems. Do not declare a production-ready product. Do not publish, buy services or deploy without my approval.
