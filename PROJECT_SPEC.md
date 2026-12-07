# IncidentIQ
**Agentic AIOps & Real-Time Root Cause Intelligence Platform**

## Problem and outcome
When a microservice fails, cascading errors hide the original cause. IncidentIQ collects actual metrics, structured logs and distributed traces from a local test application, detects anomalies, ranks plausible root causes and generates an evidence-backed investigation report. It is a read-only decision-support prototype, not a production autonomous SRE.

## MVP architecture
Traffic generator -> gateway -> orders -> inventory -> PostgreSQL (demo DB). Instrument the services using OpenTelemetry Python tracing, Prometheus metrics and structured JSON logs with trace IDs. Send traces through an OpenTelemetry Collector to Jaeger. Prometheus scrapes metrics. A small bounded log ingestion path persists structured logs for analysis; document whether this path is push or pull. Separate the IncidentIQ API and its SQLite store from the demo application. A background poller retrieves telemetry from allowlisted local sources, aggregates aligned time windows and exposes incident updates via SSE or polling. A graph is derived from observed parent-child spans; report missing trace coverage. React dashboard uses actual backend responses.

## Technical scope
- Python 3.11, FastAPI, Pydantic, pytest; Python HTTP clients with timeouts.
- React, TypeScript, Vite; charting and graph visualization libraries chosen for maintainability.
- Docker Compose with localhost bindings; lightweight services and pinned compatible multi-architecture images. No Kubernetes, Kafka, Redis, GNN, or large model training in MVP.
- Prometheus, OpenTelemetry Collector, Jaeger, structured JSON logs. Persist incident metadata and bounded evidence in SQLite; demo database uses PostgreSQL.
- Statistical rolling z-score/EWMA and Isolation Forest comparison on request rate, error rate, latency, and available resource features. Train on healthy windows; fit preprocessing on training only. Handle warmup/missing telemetry explicitly. Version model and feature schema.
- NetworkX dependency graph and explainable ranking using temporal order, anomaly severity, downstream relationships and trace evidence. Compare to naive highest-anomaly baseline. Report candidate rankings, not guaranteed causes.
- Investigation workflow: metrics -> traces -> logs -> relevant runbooks -> evidence validation -> report. Read-only typed tools, bounded steps/time, no arbitrary shell/URL. Start with deterministic report generation; then integrate LangGraph and optional configurable local Ollama or approved cloud model. Fail gracefully if LLM unavailable. Evidence IDs must refer to observed telemetry; validate generated references and abstain when evidence is inadequate. Treat retrieved text as untrusted. Add a small runbook corpus and retrieval baseline (TF-IDF/BM25); optional embeddings only if evaluated.

## Local lab scenarios
Normal traffic, bounded inventory latency, controlled inventory errors, bounded orders-to-database connection failure, recovery. Fault control changes only the owned demo via an explicit local endpoint; keep duration capped and expose reset. Store ground truth in a separate evaluation manifest unavailable to the detector/investigator. Repeat each scenario under varied load and time seeds. No real external targets or sensitive data.

## UI
Professional responsive dark/light dashboard: overview, live metrics (request rate, p95 latency, error rate), service graph, incident queue, investigation report with evidence IDs and timestamps, lab scenario controls (local demo only), evaluation tab. Show connection status, loading, errors, data source, last update time and whether live demo/replay. Do not show invented numbers as measured data. Provide normal -> failure -> detection -> ranked diagnosis -> recovery demo.

## API contract (initial, refine and document)
GET /health; GET /api/services; GET /api/metrics; GET /api/incidents; GET /api/incidents/{id}; POST /api/incidents/{id}/investigate; GET /api/evaluations; GET /api/events (SSE optional). Demo scenario controls live on the separate local lab service and use allowlisted scenario IDs and bounded durations. Validate inputs, use consistent response schemas and document curl examples.

## Evaluation
Compare threshold alerts vs Isolation Forest; compare highest anomaly vs graph ranking vs graph + evidence workflow on identical held-out runs. Report anomaly precision/recall/F1, false alerts, detection latency, RCA Top-1/Top-3, evidence validity, investigation time and abstention coverage. Explain ground truth, time tolerance, sample sizes and limitations. Keep reproducible seeds, data provenance and measured results. Add a small RCAEval adapter only after the local lab works; verify dataset version, license and format; do not conflate local and external benchmark results.

## Suggested layout
```
IncidentIQ/
  AGENTS.md
  PROJECT_SPEC.md
  BUILD_PHASES.md
  README.md
  .env.example
  .gitignore
  compose.yaml
  backend/
    app/           # API, telemetry, detection, rca, investigation, persistence
    tests/
  frontend/
  lab/             # microservices, bounded fault controls, traffic generator
  infra/           # collector, prometheus and trace backend configurations
  evaluation/      # scripts, manifests, baseline comparison
  runbooks/
  docs/            # architecture, progress, model notes, demo guide
```

## Completion criteria
Fresh clone can be started by documented commands on Apple Silicon; live telemetry is verifiable directly in Prometheus/Jaeger and IncidentIQ; fault/recovery demonstration works; diagnosis includes trace/log/metric evidence and uncertainty; baseline comparison is reproducible; tests and frontend build run; no secrets committed; no unsupported performance claims. Public hosted demo is optional and should use a safe read-only replay, not public fault controls.

## References
- https://opentelemetry.io/docs/demo/
- https://opentelemetry.io/docs/languages/python/
- https://github.com/phamquiluan/RCAEval
- https://scikit-learn.org/stable/modules/outlier_detection.html
- https://networkx.org/documentation/stable/
