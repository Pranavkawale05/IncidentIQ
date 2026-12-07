# IncidentIQ progress

## Phase 1 — Foundation and live telemetry

Implemented the Compose lab, checkout traffic, PostgreSQL stock query, OpenTelemetry Collector and Jaeger pipeline, Prometheus scrapes, structured logging, the FastAPI telemetry API, the React dashboard and the expiring inventory error scenario. Scope follows [BUILD_PHASES.md](../BUILD_PHASES.md).

### Environment

- Apple Silicon host (`arm64`), Docker engine `linux/aarch64`, Docker 29.10.1 and Compose v5.8.1.
- Host Python 3.11.14 via `python3.11`, Node v22.22.0, npm 10.9.4. Default `python3` resolves to 3.14.2.
- Docker engine access and the initial dependency downloads required approval in the managed shell.

### Verification

| Command | Result |
| --- | --- |
| `docker compose config -q` | Passed Compose validation |
| `.venv/bin/python -m pytest -q` | 13 passed. One Starlette TestClient warning for AnyIO's deprecated BlockingPortal alias |
| `npm --prefix frontend ci --cache "$PWD/.npm-cache" --offline --no-audit --no-fund` | Installed 21 packages from the locally populated npm cache |
| `npm --prefix frontend run build` | TypeScript and Vite production build passed |
| `DEMO_MODE=true docker compose up --build -d` | Built the stack and started all ten services on the ARM64 Docker engine |
| `docker compose ps` | All ten containers were up. PostgreSQL passed its health check |
| `python3.11 scripts/verify_phase1.py` | Passed with exit code 0. API health, frontend HTML and the frontend metrics proxy responded |
| `docker compose stats --no-stream` | Approximately 368 MiB total container memory in one local snapshot, excluding Docker Desktop overhead |

The first localhost attempt from the sandbox could not connect. The approved rerun reached the published ports and verified the following on December 7, 2026.

| Experiment stage | Checkout status | Gateway 5xx | Orders 5xx | Inventory 5xx |
| --- | --- | --- | --- | --- |
| Healthy | 200 | 0.0% | 0.0% | 0.0% |
| Simulated inventory error | 503 | 32.3% | 24.6% | 23.3% |
| Reset and rolling window cleared | 200 | 0.0% | 0.0% | 0.0% |

The script checked that all three direct Prometheus scrape targets were up. Jaeger trace `ab06646e25c054a697fc50f6960ce13f` contained seven spans, including the inventory PostgreSQL query. The inventory JSON log matched the trace ID and the inventory span ID. During the simulated fault the script also observed an inventory log with status 503. Observed error rates are rolling-window samples from one run. Each service is scraped independently.

### Limitations

- One controlled scenario returns HTTP 503 from inventory. The steady generator and single seeded SKU prioritize reproducibility over load realism.
- Prometheus metrics describe request outcomes and sampled quantiles. The dashboard uses 30-second rolling windows and can show residual errors after checkout recovers.
- Jaeger uses a bounded in-memory store. The API reads a bounded per-service log tail backed by memory. Docker retains rotated stdout for inspection.
- SQLite incident storage and automated detection start in Phase 2. The current API serves telemetry on demand for a polling UI. Graph ranking, agent workflows and benchmarks belong to later phases.

### Next phase

After Phase 1 review, use aligned telemetry windows to gather separate healthy, validation and test runs for the threshold and Isolation Forest comparison. Keep scenario ground truth in evaluation data outside the detection input.
