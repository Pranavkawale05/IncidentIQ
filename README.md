# IncidentIQ

IncidentIQ is a local AIOps lab for following a checkout request across services and seeing how an inventory failure affects upstream traffic. It provides a live telemetry dashboard, bounded demo faults, four anomaly detectors, and evidence-backed root cause investigations. It uses synthetic checkout requests against an owned demo with a real PostgreSQL read per healthy request.

[Public recorded demo](https://pranavkawale05.github.io/IncidentIQ/) · [Phase 7 local preview](docs/DEPLOYMENT.md#public-portfolio-replay) · [Portfolio and interview guide](docs/PORTFOLIO.md)

The enhanced nine-page public dashboard is implemented locally. The public URL still serves the historical replay. The local live dashboard uses the owned Compose stack. The static dashboard opens the checked-in recordings without Docker or a model provider.

![Phase 7 recorded Overview](docs/screenshots/phase7/overview.jpg)

[Recorded investigator](docs/screenshots/phase7/investigator.jpg) · [Recorded service topology](docs/screenshots/phase7/topology.jpg) · [Recorded mobile overview](docs/screenshots/phase7/overview-mobile.jpg)

## What IncidentIQ solves

A failing dependency can make an entire request path return errors. IncidentIQ records what each service observed, groups related symptoms and presents a candidate cause with supporting evidence. The live threshold policy is the default. A ranked candidate is a diagnostic lead for human review.

```mermaid
flowchart LR
    Traffic[Checkout workload] --> Gateway --> Orders --> Inventory --> PostgreSQL
    Gateway & Orders & Inventory --> Prometheus
    Gateway & Orders & Inventory --> Collector[OpenTelemetry Collector]
    Collector --> Jaeger
    Prometheus & Jaeger --> API[FastAPI detection and RCA]
    Gateway & Orders & Inventory -->|Structured logs| API
    API <--> SQLite[(SQLite archive)]
    SQLite --> Investigator[LangGraph investigator]
    Runbooks --> Investigator
    Investigator --> API
    API --> Dashboard[React dashboard]
    Replay[Sanitized recordings] --> Static[Read-only portfolio replay]
```

**Stack.** Python 3.11, FastAPI, scikit-learn, NetworkX, LangGraph, SQLite, PostgreSQL, Prometheus, OpenTelemetry, Jaeger, MiniLM/ONNX Runtime, FAISS, React, TypeScript, Vite, Playwright and Docker Compose.

![IncidentIQ Infrastructure Overview](docs/screenshots/overview.png)

[Service topology](docs/screenshots/topology.png) · [AI Investigator](docs/screenshots/investigator.png) · [Mobile view](docs/screenshots/overview-mobile.png)

## Final measured benchmarks

| Experiment | Result |
| --- | --- |
| Held-out detection across diversified workloads | 816 observations across 16 runs. Threshold 66.7% F1. Original forest 51.6%, selected forest 63.9%. Forest false-positive rate fell from 83.3% to 16.7% under the common protocol. |
| Local RCA | Hybrid 10/10 Top-1, PageRank 6/10. Hybrid median correct localisation 15.10 s. Removing local-origin attributes reduced Hybrid to 4/10. |
| External RCAEval RE1-OB subset | Robust metric ranking 16/25 Top-1 and 24/25 Top-3 with known onset. Trace-dependent Hybrid abstained on all 25. |
| Retrieval on held-out authored queries | Recall@3 was 48.8% BM25, 70.2% semantic and 60.7% Hybrid on 14 answerable questions. |
| Investigation workflow | Nine valid paired reports per mode, 196/196 valid references, 3/3 required abstentions and eight real Llama 3 completions. |

These small lab, authored-fixture and external-subset results describe the tested conditions. The Phase 2 snapshot retains its original protocol and historical scores. [Reproduce the benchmarks](docs/FINAL_BENCHMARKS.md) · [Historical model evaluation](docs/MODEL_EVALUATION.md)

## Algorithms and evidence

Isolation Forest learns which healthy feature vectors are easy to separate from the rest. Per-service fitting and validation can reduce false alarms where services behave differently. Threshold detection remains the live default because it had higher held-out alert-state F1. RCA uses NetworkX PageRank as a baseline and combines local span evidence, exclusive latency, timing and dependencies in the Hybrid ranker. BM25 looks for shared terms, while MiniLM encodes semantic similarity. The investigator validates structured claims against archived evidence before and after the optional model selects highlights. [Architecture](docs/ARCHITECTURE.md) · [Root cause ranking](docs/ROOT_CAUSE_ANALYSIS.md) · [Investigation](docs/AGENTIC_AI.md)

## Portfolio replay and security

The separate Vite replay build combines sanitized recordings and aggregate benchmarks. It requires only static hosting and can be previewed locally without Docker. The live lab retains localhost bindings, read-only investigator tools and CLI-only fault controls. [Deployment](docs/DEPLOYMENT.md) · [Security audit](docs/SECURITY_AUDIT.md) · [Portfolio copy and interview guide](docs/PORTFOLIO.md) · [Phase 6 verification](docs/FINAL_VERIFICATION.md) · [Phase 7 verification](docs/PHASE7_FINAL_VERIFICATION.md) · [Replay provenance and reproduction](docs/PHASE7_DATA_PROVENANCE.md)

## Start the lab

Prerequisites are Docker with Compose v2 or later and an available Docker engine. Python 3.11 and Node 22 are needed for host-side verification and development only. No API keys or external telemetry services are required. Initial builds fetch public images and dependencies.

From the repository root:

```sh
docker compose config --quiet
DEMO_MODE=true docker compose up --build -d
docker compose ps
```

Omit `DEMO_MODE=true` to start with fault routes disabled. If changing the setting on an existing stack, use `docker compose up -d` with the desired setting so Compose recreates the affected demo containers when required. `.env.example` documents the setting. PostgreSQL initializes its demo SKU on first boot. The dashboard can take up to 30 seconds to populate while Prometheus collects enough scrapes.

| Local address | Purpose |
| --- | --- |
| [127.0.0.1:5173](http://127.0.0.1:5173) | React dashboard |
| [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) | IncidentIQ read API and OpenAPI |
| [127.0.0.1:8010/checkout](http://127.0.0.1:8010/checkout) | Read-only demo checkout |
| [127.0.0.1:8011](http://127.0.0.1:8011) | Inventory and optional demo fault controls |
| [127.0.0.1:8012](http://127.0.0.1:8012) | Orders and optional demo fault controls |
| [127.0.0.1:9090](http://127.0.0.1:9090) | Prometheus |
| [127.0.0.1:16686](http://127.0.0.1:16686) | Jaeger |

Stop and resume the same containers:

```sh
docker compose stop
docker compose start
```

Container logs and named volumes, including SQLite detection state, survive `stop`. Jaeger's in-memory traces and the services' in-memory log buffers start empty when their processes restart. To remove the stopped containers and the project network while preserving the named volumes, use `docker compose down`.

## Verify a failure and recovery

Run the automated smoke check against the running stack with demo mode enabled. It uses Python's standard library, verifies the three services and a trace-to-log join, activates the inventory fault, then resets it and waits for the rolling rates to recover.

```sh
python3.11 scripts/verify_phase1.py
```

To walk through the same experiment manually:

```sh
curl -fsS http://127.0.0.1:8000/health
curl -i http://127.0.0.1:8010/checkout

curl -fsS -X POST http://127.0.0.1:8011/lab/fault \
  -H 'X-IncidentIQ-Demo: 1' -H 'Content-Type: application/json' \
  -d '{"scenario":"inventory_error","duration_seconds":60}'

curl -i http://127.0.0.1:8010/checkout
curl -fsS 'http://127.0.0.1:8000/api/logs?service=inventory&limit=5'
curl -fsS 'http://127.0.0.1:8000/api/traces?service=gateway&limit=5'
docker compose logs --no-color --tail=5 inventory

curl -fsS -X POST http://127.0.0.1:8011/lab/reset -H 'X-IncidentIQ-Demo: 1'
curl -i http://127.0.0.1:8010/checkout
```

A healthy checkout returns HTTP 200. The simulated fault returns 503 at inventory, which propagates through orders and gateway. Watch the 5xx rate rise for all three services. After reset, successful requests resume immediately while the rolling rate takes roughly one window to clear. If left active, the fault expires automatically within the requested 1–120 seconds. The demo mode switch and control header are local lab safeguards.

To check the raw evidence, open **Status → Target health** in Prometheus or run `up{job="demo"}` in its query interface. In Jaeger, search for service `gateway` or open a trace using the `trace_id` from a request log. A healthy trace includes the gateway, orders, inventory and a PostgreSQL query span recorded by inventory.

## How telemetry moves

- **Requests.** The traffic generator makes one checkout at a time and sleeps 500 ms between requests. Gateway calls orders, orders calls inventory and inventory reads the seeded SKU in PostgreSQL. Each service has one worker and explicit network timeouts. PostgreSQL uses trust authentication on a private Compose network shared with inventory.
- **Metrics.** Prometheus scrapes the three business routes' counters and latency histograms every five seconds. FastAPI queries Prometheus for 30-second rolling request and 5xx rates and a histogram estimate of p95, the latency below which roughly 95% of requests completed. The dashboard polls the read API and shows two minutes of aligned samples. Missing values appear as gaps.
- **Traces.** The OpenTelemetry SDK creates server, outbound HTTP and database spans. W3C trace context travels on the HTTP requests, so Jaeger can reconstruct the sequence. The Collector batches spans and forwards them over OTLP to Jaeger. PostgreSQL itself has no tracing agent.
- **Logs.** Each service writes a UTC JSON record with its status, duration, trace ID and span ID. Docker retains rotated stdout logs. The API pulls the most recent records from a fixed list of service endpoints backed by bounded in-memory buffers. This gives a distinct signal for individual request outcomes without a separate log server.
- **Resources.** The ten services have combined configured memory limits of 1,920 MiB. This excludes Docker Desktop and build overhead. Jaeger keeps up to 3,000 traces in memory, Prometheus is configured for six hours or 128 MB of retained blocks, the lab shares one Python image, and the backend layers single-threaded ML dependencies separately.

Phase 2 scores the aligned observations and records affected services as incidents. Phase 3 correlates those incidents from observed trace paths and archives evidence for root cause ranking. See the [architecture](docs/ARCHITECTURE.md) for the feature and detector definitions.

## Read API

| Route | Response |
| --- | --- |
| `GET /health` | API liveness |
| `GET /api/services` | Latest Prometheus scrape status for each demo service, or `null` before its first scrape |
| `GET /api/metrics` | Timestamped two-minute series for request rate, 5xx ratio and p95 latency in milliseconds |
| `GET /api/logs?service=inventory&limit=20` | Up to 50 newest request events for one demo service |
| `GET /api/traces?service=gateway&limit=5` | Up to 10 Jaeger trace summaries, including IDs, start times, services and span counts |

The scrape status describes whether Prometheus could collect from the service. Use its business-route 5xx rate to see failures even when scraping remains healthy. A telemetry upstream failure produces HTTP 503 on the affected endpoint. All consumers in this lab use dedicated local sources.

## Phase 2 experiment and live verification

Start the demo with fault controls enabled. The threshold detector can open and recover incidents after warmup even before a local Isolation Forest artifact is available. Wait for a healthy checkout and let the collector run by itself while it controls fault/reset. Use a new output directory for each experiment. The default schedule takes about 15 minutes.

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install --no-cache-dir -r requirements-dev.txt

python3.11 -m evaluation.collect --output evaluation/data/phase2-seed42 --seed 42
.venv/bin/python -m evaluation.train --data evaluation/data/phase2-seed42
.venv/bin/python -m evaluation.evaluate --data evaluation/data/phase2-seed42

docker compose restart backend
python3.11 scripts/verify_phase2.py
```

Training fits a seeded shared Isolation Forest on healthy observations. A separate validation split sets the decision threshold. Evaluation compares it with the threshold, rolling Z-score and EWMA on held-out runs. The versioned Joblib artifact and evaluation JSON are written under ignored `.incidentiq/artifacts/`. Compose mounts them into the backend. Inference uses local artifacts after restart, and the dashboard shows the model version and experiment results. See the [model evaluation](docs/MODEL_EVALUATION.md) for eligibility rules and limitations.

SQLite lives in the `detection-data` Compose volume. The default detector confirms after two consecutive anomalous buckets and recovers after three normal buckets. The dashboard shows the rolling window aging out before the incident recovers. Set `INCIDENTIQ_DETECTION_CONFIG` to a JSON object to override validated defaults. For example, set `{"confirm_samples":3,"recovery_samples":4,"poll_seconds":1}` and recreate the backend with `docker compose up -d --no-deps backend`. Use `--history-points` during training if overriding the default four prior buckets, and pass the matching detector settings as JSON via `--config` in evaluation.

Phase 2 read endpoints:

| Route | Response |
| --- | --- |
| `GET /api/anomalies/current` | Latest evidence and all detector scores per service, plus freshness |
| `GET /api/anomalies/history?service=inventory&limit=120` | Chronological stored score history for one service |
| `GET /api/incidents?status=active` | Active incident records. Use `status=recovered` for recovered history or omit the filter for both |
| `GET /api/incidents/{id}` | Persistent status, detection and recovery timestamps, and original detection evidence |
| `GET /api/models` | Model readiness, metadata, detector policy and collection status |
| `GET /api/evaluations` | Last local held-out results for the loaded model (404 until generated) |

Inspect a running detector directly:

```sh
curl -fsS http://127.0.0.1:8000/api/models
curl -fsS 'http://127.0.0.1:8000/api/incidents?status=active'
curl -fsS 'http://127.0.0.1:8000/api/anomalies/history?service=inventory&limit=12'
```

## Phase 3 root cause analysis

The dashboard shows the observed dependency graph, sampled edge latency and errors, correlated incidents, ranked candidates, and archived evidence. Start the stack with `DEMO_MODE=true` for the live checks. Keep the Phase 2 Isolation Forest artifact mounted if running the Phase 2 smoke check.

```sh
python3.11 -m scripts.verify_phase3
python3.11 -m evaluation.rca_collect --output evaluation/data/phase3-new42 --seed 42
.venv/bin/python -m evaluation.rca_evaluate --data evaluation/data/phase3-new42 --verify-replay
```

Run the smoke test and the benchmark sequentially. Use a new output directory for each benchmark. The default schedule takes about 13 minutes and leaves the faults reset. Raw observed snapshots and ground-truth manifests are separate, ignored local files. See [ranking, graph semantics, and scenarios](docs/ROOT_CAUSE_ANALYSIS.md) and [results and protocol](docs/MODEL_EVALUATION.md).

| Route | Response |
| --- | --- |
| `GET /api/rca/graph` | Directed graph, sampled edge statistics, coverage, and provenance |
| `GET /api/rca/graph/edges/inventory/postgres` | Edge measurements with recent supporting trace spans |
| `GET /api/rca/incidents?status=active` | Correlated incident summaries. Use `status=recovered` for history |
| `GET /api/rca/incidents/{id}` | Saved incident membership, rankings, cited metrics, logs and traces |
| `GET /api/rca/incidents/{id}/rankings` | All four rankings, evidence IDs and observed propagation paths |

## Phase 4 AI Investigator

Open a correlated incident in the dashboard and select **Investigate**. Reports use deterministic evidence rendering by default. The UI shows persisted workflow steps, cited claims, reviewed history, provenance, and manual recommendations. **Regenerate** creates another version from the incident's available archive.

```sh
.venv/bin/python -m pip install --no-cache-dir -r requirements-dev.txt
python3.11 -m scripts.fetch_embeddings
DEMO_MODE=true docker compose up --build -d
python3.11 -m scripts.verify_phase4
.venv/bin/python -m evaluation.ai_evaluate
```

The model download is optional and goes into this repository. Keyword-only retrieval is reported explicitly when local embedding assets are missing. The smoke script requires the owned lab in demo mode and resets its fault in a cleanup step. [Workflow and provider setup](docs/AGENTIC_AI.md) · [Retrieval and index](docs/RAG_PIPELINE.md) · [Evaluation](docs/AI_EVALUATION.md)

| Route | Response |
| --- | --- |
| `POST /api/ai/incidents/{id}/reports` with `{}` | Start or reuse a report for a correlated RCA incident. Send `{"regenerate":true}` to append a version |
| `GET /api/ai/reports/{id}` | Actual job status, completed steps, workflow version, elapsed time and report |
| `GET /api/ai/reports?incident_id={id}` | Saved report history for the incident |
| `GET /api/ai/reports/{id}/citations` | Archived report citations |
| `POST /api/ai/knowledge/search` | Read-only search with query, optional service and tag, mode, and bounded top-k |
| `GET /api/ai/provider` | Provider configuration status with model name and no secrets |
| `GET /api/ai/evaluation` | Local evaluation output if generated |

## Phase 5 dashboard

The local workspace includes Overview, Live Monitoring, Service Topology, Incidents, AI Investigator, Failure Laboratory, ML Evaluation, Knowledge Base and Settings. Each page supports direct links. The browser laboratory observes the demo and provides copyable terminal commands. Report export uses the browser's Print / Save PDF action.

[UI design, API routes and screenshots](docs/UI_DESIGN.md) · [Full demonstration and browser verification](docs/DEMO_GUIDE.md)

## Development checks

From the repository root:

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install --no-cache-dir -r requirements-dev.txt
.venv/bin/python -m pytest -q
npm --prefix frontend ci --cache "$PWD/.npm-cache" --no-audit --no-fund
npm --prefix frontend run build
docker compose config --quiet
```

For frontend development against the running backend, run `npm --prefix frontend run dev -- --port 5174` and visit `http://127.0.0.1:5174`. The dev server proxies API requests to port 8000.

- `lab/` contains demo services, the traffic loop, fault state and shared instrumentation.
- `backend/` contains the FastAPI read API, telemetry adapters and tests.
- `frontend/` contains the React dashboard, pinned npm lockfile and serving image.
- `infra/` contains the Python image, PostgreSQL bootstrap and telemetry configuration.
- `evaluation/` contains offline collection, training and evaluation.
- `scripts/verify_phase1.py` and `scripts/verify_phase2.py` run the live acceptance checks.
- `docs/PROGRESS.md` records results and known limitations.

## Limitations and future work

The lab uses a single checkout topology and bounded controlled faults. Overlapping windows within each run are correlated. Hybrid RCA loses coverage without local-origin trace attributes, and the external metrics-only subset cannot validate trace-based ranking. The authored retrieval set is small and all retrieval methods returned hits on out-of-scope questions. Test on additional topologies, larger independent runs, partial traces and externally sourced multi-signal evidence before making broader accuracy claims.

## Licensing

The repository has no project license applied. Apache-2.0 is an option for the author's original code and documentation, subject to author approval. Dependencies, images and model assets retain their upstream terms. Runtime components include React and FastAPI under MIT, scikit-learn and NetworkX under BSD-style terms, and OpenTelemetry and Prometheus under Apache-2.0. The pinned MiniLM variant, original embedding model and optional Llama 3 weights have separate upstream terms. RCAEval Zenodo v2 data is CC BY 4.0 and the upstream framework is MIT; the archive is downloaded independently. [Embedding setup](docs/RAG_PIPELINE.md) · [External archive attribution](docs/FINAL_BENCHMARKS.md#external-benchmark-subset)
