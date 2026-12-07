# IncidentIQ architecture

## Local request and telemetry paths

```mermaid
flowchart LR
    Traffic --> Gateway --> Orders --> Inventory --> PostgreSQL
    Gateway --> Prometheus
    Orders --> Prometheus
    Inventory --> Prometheus
    Gateway --> Collector
    Orders --> Collector
    Inventory --> Collector
    Collector --> Jaeger
    Prometheus --> Worker
    Worker --> SQLite
    Artifacts[Local model artifacts] --> Worker
    SQLite --> FastAPI
    Prometheus --> FastAPI
    Jaeger --> FastAPI
    Inventory --> FastAPI
    FastAPI --> React
```

The demo generates synthetic checkout requests and performs real reads from a seeded PostgreSQL database. Prometheus scrapes the three request-serving services every five seconds. Their OpenTelemetry spans flow through the Collector to Jaeger. Each service also emits UTC JSON logs with trace and span IDs. The Phase 1 read API continues pulling bounded log tails from all three services.

The Phase 2 worker runs in a single FastAPI process on the Compose network. It uses four fixed Prometheus instant queries at the same UTC five-second timestamp for target freshness, request rate, 5xx ratio and p95. The poll loop checks the grid every two seconds by default and allows the scrape to settle before querying. SQLite timestamps are UTC. Published ports stay on loopback.

## Observation and feature contract

Each observation includes the service, timestamp, requests/second, 5xx responses divided by total responses, and histogram-based p95 in milliseconds. Each metric summarizes the preceding 30 seconds. The worker rejects nonfinite values, negative rates and latency, ratios outside [0, 1], misaligned results, and data from targets with a failed or stale scrape. Absent and invalid values stay null. When error ratio or latency is undefined during zero traffic, the worker reports insufficient data.

Feature schema `v1` has 15 values in a fixed order. It first includes the three current metric values, then the following four fields for each metric in the same order:

| Field | Definition | Purpose |
| --- | --- | --- |
| Past mean | Mean of the previous four observations by default | Summarizes recent traffic or service behavior |
| Past standard deviation | Population standard deviation of those prior observations | Describes typical short-term variability |
| Delta per second | Current value minus the previous value, divided by five seconds | Highlights sudden changes |
| Past mean deviation | Current value minus the past mean | Measures departure from the recent level |

The four-point history spans 20 seconds. Each point summarizes a raw 30-second window, so the maximum raw lookback is 50 seconds. The model emits warmup until its history contains enough aligned points. A missing current metric or a null in its prior window yields insufficient data. A gap in timestamps breaks continuity. A valid measured zero remains zero.

## Detectors and lifecycle

- **Threshold** reports the largest ratio of observed 5xx rate to its configured maximum, p95 to its maximum, and the configured minimum request rate to observed request rate. Its cutoff is 1.
- **Rolling Z-score** compares the current value to the mean of the preceding observations. The denominator is the larger of the past standard deviation and the configured metric-specific noise floor.
- **EWMA** gives more weight to the more recent prior values, with configurable alpha. It compares the current value to that weighted level using the same scale and noise floors. Both statistical methods look for an upward error or latency excursion and allow a two-sided change in traffic.
- **Isolation Forest** uses a shared, seeded scikit-learn ensemble trained on healthy vectors and a threshold calibrated on validation. Higher IncidentIQ scores indicate greater abnormality. Its tree scores and thresholds have a different scale from the statistical scores. Use each method's own cutoff when comparing decisions. [Isolation Forest score definition](https://scikit-learn.org/1.7/modules/generated/sklearn.ensemble.IsolationForest.html)

All four methods score live. The configured primary detector drives incidents. The default is the transparent threshold policy. Two contiguous anomalous observations open an incident, and three contiguous normal observations mark it recovered. A missing or warmup interval breaks the streak. SQLite stores the observation, scores and incident transitions in one transaction. A unique index enforces at most one active incident per service. The evidence snapshot and ID survive recovery. Severity is high at a measured 5xx ratio of at least 50% or p95 of at least 500 ms, and medium otherwise.

SQLite retains up to 24 hours of observations and recovered incidents by default. Active incidents are retained until recovery. WAL mode allows read endpoints to operate while the worker writes. The storage volume survives container replacement. The model and evaluation are local artifacts mounted read-only. Restart the backend to load a new model. The statistical detectors continue when the artifact is missing or incompatible. Joblib artifacts can execute code during loading, so the runtime expects locally trained artifacts. Ground truth is stored in a separate directory used exclusively by offline scripts.

## Interfaces

The existing Prometheus metrics view continues to poll independently. The React additions display live scores, readiness, each service's recent states, incident evidence and a separate held-out comparison. Readiness also reports the last collection timestamp and any upstream collection error. FastAPI serves all displayed data. [README](../README.md)

## Phase 3 evidence flow

A second backend poller reads allowlisted Jaeger trace queries. It normalizes spans and builds an observed directed NetworkX graph. It joins abnormal paths with existing Phase 2 incidents in the SQLite store and pulls bounded JSON request logs from the participating demo sources. A separate RCA archive in the same database stores each correlated incident's evidence, rankings, and recovery state. The Phase 2 detector and its threshold policy continue independently. The React graph and evidence inspector read the typed RCA API. Ground-truth scenario manifests stay in the ignored evaluation directory. [Graph and ranking semantics](ROOT_CAUSE_ANALYSIS.md)

## Phase 4 investigator

The AI endpoints reserve one bounded, versioned SQLite job per correlated incident. LangGraph orchestration uses read tools against the reservation's frozen Phase 3 archive. BM25 and optional MiniLM/FAISS search the original runbooks, and a separate allowlist gates reviewed local incident history. The report generator renders deterministic claims, optionally asks a configured model to select a few claim IDs, then validates the final report. The dashboard polls actual workflow steps and reads the saved citations and report history. Detection and graph RCA run independently of optional inference. [Workflow and security](AGENTIC_AI.md) · [Retrieval](RAG_PIPELINE.md)

## Phase 5 workspace

The React dashboard now has nine browser routes behind a shared sidebar and status bar. It consumes the existing metrics, detection, RCA, investigator, and retrieval contracts. Shared telemetry polling uses the shell context, while route-specific evidence polls are cancelled on navigation. The topology uses lazy-loaded React Flow, and charts render actual timestamps and nullable values. Evaluation uses API results and versioned snapshots of prior measured runs.

Two read-only dashboard endpoints expose backend health and local status. `/api/system` reads fixed service status endpoints and the current backend's knowledge and retention configuration. The demonstration browser has no mutation bridge. It observes faults activated via the existing terminal route. [UI architecture and routes](UI_DESIGN.md) · [Demo walkthrough](DEMO_GUIDE.md)

## Phase 6 extensions

Offline collectors and scorers keep raw evidence, split manifests and frozen selections in ignored local paths. The ML Evaluation view reads a sanitized aggregate snapshot alongside its prior versions. The live API keeps full report lists for existing clients and offers an optional lightweight preview for dashboard polling. A separate Vite build renders captured telemetry and canonical report facts with no backend or provider connection. [Benchmarks](FINAL_BENCHMARKS.md) · [Operating modes](DEPLOYMENT.md)
