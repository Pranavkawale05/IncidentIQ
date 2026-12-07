# IncidentIQ

IncidentIQ is a local AIOps lab for following a checkout request across services and seeing how an inventory failure affects upstream traffic. Phase 1 provides a live telemetry dashboard and a bounded, reversible fault. It uses synthetic checkout requests against an owned demo with a real PostgreSQL read per healthy request.

## Start the lab

Prerequisites are Docker with Compose v2 or later and an available Docker engine. Python 3.11 and Node 22 are needed for host-side verification and development only. No API keys or external telemetry services are required. Initial builds fetch public images and dependencies.

From the repository root:

```sh
docker compose config --quiet
DEMO_MODE=true docker compose up --build -d
docker compose ps
```

Omit `DEMO_MODE=true` to start with fault routes disabled. If changing the setting on an existing stack, use `docker compose up -d` with the desired setting so Compose recreates inventory when required. `.env.example` documents the setting. PostgreSQL initializes its demo SKU on first boot. The dashboard can take up to 30 seconds to populate while Prometheus collects enough scrapes.

| Local address | Purpose |
| --- | --- |
| [127.0.0.1:5173](http://127.0.0.1:5173) | React dashboard |
| [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) | IncidentIQ read API and OpenAPI |
| [127.0.0.1:8010/checkout](http://127.0.0.1:8010/checkout) | Read-only demo checkout |
| [127.0.0.1:8011](http://127.0.0.1:8011) | Inventory and optional demo fault controls |
| [127.0.0.1:9090](http://127.0.0.1:9090) | Prometheus |
| [127.0.0.1:16686](http://127.0.0.1:16686) | Jaeger |

Stop and resume the same containers:

```sh
docker compose stop
docker compose start
```

Container logs and named volumes survive `stop`. Jaeger's in-memory traces and the services' in-memory log buffers start empty when their processes restart. To remove the stopped containers and the project network while preserving the named volumes, use `docker compose down`.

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
- **Resources.** The ten services have combined configured memory limits of 1,536 MiB. This excludes Docker Desktop and build overhead. Jaeger keeps up to 3,000 traces in memory, Prometheus is configured for six hours or 128 MB of retained blocks, and Python services share one application image.

Telemetry is the input for later anomaly detection and root-cause ranking. This phase records observations and lets you correlate them across signals.

## Read API

| Route | Response |
| --- | --- |
| `GET /health` | API liveness |
| `GET /api/services` | Latest Prometheus scrape status for each demo service, or `null` before its first scrape |
| `GET /api/metrics` | Timestamped two-minute series for request rate, 5xx ratio and p95 latency in milliseconds |
| `GET /api/logs?service=inventory&limit=20` | Up to 50 newest request events for one demo service |
| `GET /api/traces?service=gateway&limit=5` | Up to 10 Jaeger trace summaries, including IDs, start times, services and span counts |

The scrape status describes whether Prometheus could collect from the service. Use its business-route 5xx rate to see failures even when scraping remains healthy. A telemetry upstream failure produces HTTP 503 on the affected endpoint. All consumers in this lab use dedicated local sources.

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
- `scripts/verify_phase1.py` runs the live acceptance check.
- `docs/PROGRESS.md` records results and known limitations.
