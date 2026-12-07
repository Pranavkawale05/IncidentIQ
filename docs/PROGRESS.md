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

## Phase 2 — Detection and incident store

Implemented the aligned Prometheus worker, causal features, threshold, Z-score, EWMA and Isolation Forest scoring, SQLite incident lifecycle, typed read endpoints and additional React views. Phase 1 routes and the telemetry demo remain available.

### Verification

| Command | Result |
| --- | --- |
| `docker compose config -q` | Passed |
| `.venv/bin/python -m pytest -q` | 22 passed, including all 13 Phase 1 tests. Existing Starlette TestClient deprecation warning appeared once |
| `.venv/bin/python -m pip --disable-pip-version-check --no-cache-dir check` | No broken requirements |
| `npm --prefix frontend run build` | TypeScript and Vite production build passed |
| `python3.11 -m evaluation.collect --output evaluation/data/phase2-seed42` | Collected 459 aligned service observations from six runs, including two validation faults and three held-out faults |
| `.venv/bin/python -m evaluation.train --data evaluation/data/phase2-seed42` | Fit on 87 healthy feature windows and calibrated on 48 healthy and 36 fault validation windows. A seeded rerun reproduced the serialized estimator byte for byte |
| `.venv/bin/python -m evaluation.evaluate --data evaluation/data/phase2-seed42` | Scored 72 eligible healthy and 54 eligible fault samples. Threshold F1 98.1%, Z-score 57.9%, EWMA 50.0%, Isolation Forest 74.5% |
| `docker compose --progress plain up -d --no-deps --build backend frontend` | Built and started the updated backend and frontend on ARM64, preserving the existing demo and telemetry containers |
| `python3.11 scripts/verify_phase2.py` | Checkout 200 → simulated 503 → 200. Exactly one incident per affected service. The same three records transitioned to recovered and the inventory score history retained the anomaly |
| `python3.11 scripts/verify_phase1.py` | Passed on the Phase 2 stack. Prometheus and checkout recovered after reset, and Jaeger trace `c5c9fee67825f805f7219c1d4e4859f0` had seven spans and matched the inventory JSON log |
| `docker compose restart backend` followed by read API checks | Isolation Forest reloaded, all three original incident IDs remained recovered, and the active incident list was empty |
| `docker compose stats --no-stream` | Approximately 528 MiB total container memory, including 105 MiB for the backend. One local snapshot, excluding Docker Desktop |

### Live evidence

The threshold detector opened all three incidents at 08:35:33 UTC on December 7, 2026. Evidence is the 30-second rolling error ratio at confirmation.

| Service | Incident ID | 5xx at detection | Recovered at (UTC) |
| --- | --- | ---: | --- |
| Gateway | `18e64b58-03ff-4865-8d0f-93f65ad4afe3` | 40.0% | 08:36:23.732 |
| Orders | `b5807637-8aaa-4526-8b7d-ff7acda3c2d5` | 32.0% | 08:36:27.763 |
| Inventory | `8a761d87-f67f-46ef-b79b-8ffdb6e9486b` | 30.0% | 08:36:27.764 |

The [architecture](ARCHITECTURE.md) describes features and state transitions. The [model evaluation](MODEL_EVALUATION.md) defines the sample and incident scoring rules. The [README](../README.md) records the full local procedure.

### Known limitations

The demonstration uses a single checkout workload and one simulated scenario. The shared Isolation Forest pools all three services. Incident confidence comes from consecutive observations, and an active record stays open while telemetry is missing. The local incident evidence stores observed service metrics and does not attribute a root cause.

### Next phase

After reviewing Phase 2, use observed spans and incident evidence to derive service dependencies and evaluate candidate ranking in Phase 3.

## Phase 3 — Graph-based root cause analysis

Added directed NetworkX edges from actual Jaeger traces, bounded evidence snapshots and correlated SQLite investigations, four ranking methods, a local five-scenario fault lab and live React graph and evidence panels. Threshold remains the default Phase 2 detector. The Phase 2 model and evaluation are independent from the new RCA dataset.

| Command | Result |
| --- | --- |
| `docker compose config -q` | Passed |
| `.venv/bin/python -m pytest -q` | 33 passed, including every Phase 1 and Phase 2 unit test. One existing Starlette TestClient warning |
| `npm --prefix frontend run build` | TypeScript and Vite production build passed |
| `python3.11 -m evaluation.rca_collect --output evaluation/data/phase3-final42 --seed 42` | Completed two development faults, two validation faults, five held-out faults and a healthy control |
| `.venv/bin/python -m evaluation.rca_evaluate --data evaluation/data/phase3-final42 --verify-replay` | All 31 saved scores and candidate orders replayed exactly. Held-out Top-1 was 1/5 for error rate, 1/5 for anomaly score, 3/5 for PageRank, and 5/5 for hybrid |
| `DEMO_MODE=true docker compose --progress plain up -d --no-deps --build gateway orders inventory traffic backend frontend` | Built and started the final ARM64 lab and UI while keeping the existing PostgreSQL, Prometheus, Jaeger and SQLite data |
| `python3.11 -m scripts.verify_phase3` | Checkout 200 → 503 → 200. PostgreSQL ranked first with a failed query span and full propagation path. Investigation `8d959fc5-c2ea-483e-bd26-8b649ddafa17` recovered with the same three member IDs and persisted evidence |
| `python3.11 scripts/verify_phase1.py` | Passed on the rebuilt stack. All three rolling 5xx rates returned to zero, and seven-span Jaeger trace `e01d7b9a9b42d4dabd9e1560b6b1fd05` correlated with an inventory log |
| `python3.11 scripts/verify_phase2.py` | Passed with Isolation Forest artifact `iforest-v1-6d4a04f6fcb334ef`. The threshold opened one incident per service and all three original records recovered |
| `docker compose stats --no-stream` | About 677 MiB in one container-memory snapshot, including 199 MiB for the backend. Excludes Docker Desktop overhead |

A two-run pilot exposed a warmup edge case in the evaluation driver. The final collection checks all three services for healthy threshold scores before injecting faults and uses a 55-second washout. The pilot is excluded from reported results.

The [RCA guide](ROOT_CAUSE_ANALYSIS.md) describes scoring, graph semantics and RCAEval compatibility. The [model evaluation](MODEL_EVALUATION.md) separates detection and RCA metrics.

### Remaining limits

Single-case held-out results per scenario and sampled traces limit generalization. PostgreSQL has client-side query evidence and no independent HTTP metrics. The local exclusive latency approximation assumes sequential nested calls. External RCAEval benchmarking is deferred to Phase 6 for service and span normalization and a pinned, independently scored dataset slice.


### Next phase

Phase 4 can use the archived evidence IDs and bounded read endpoints to validate deterministic investigation reports before adding the optional agent or retrieval components.

## Phase 4 — Agentic investigation and hybrid retrieval

Implemented the eight-node LangGraph workflow, scoped archive reads, authored runbooks, BM25 and optional local MiniLM/FAISS retrieval, guarded Ollama and Groq providers, deterministic evidence validation, versioned report storage, API and dashboard panel. The live default remains deterministic. Phase 2 and Phase 3 benchmarks were preserved.

| Command | Actual result |
| --- | --- |
| `docker compose config -q` | Passed |
| `.venv/bin/python -m pytest -q` | 47 passed, including the 33 existing tests. Six dependency deprecation warnings |
| `npm --prefix frontend run build` | TypeScript and Vite build passed |
| `python3.11 -m scripts.fetch_embeddings` | Downloaded the pinned ARM64 encoder and tokenizer and recorded checksums |
| `python3.11 scripts/verify_phase1.py` | Passed metrics, seven-span trace, log correlation and recovery on the Phase 4 stack |
| `python3.11 scripts/verify_phase2.py` | Passed threshold incident creation, deduplication and recovery with the same Isolation Forest artifact |
| `python3.11 -m scripts.verify_phase3` | Passed live PostgreSQL attribution, grouped propagation and recovery |
| `python3.11 -m scripts.verify_phase4` | Passed on the final build. Hybrid search and deterministic report completed in 29.071 ms, followed by recovery and a second report version |
| `.venv/bin/python -m evaluation.ai_evaluate --ollama llama3:latest` | Compared all three retrieval modes, five deterministic fixtures, four invalid drafts and two real local LLM selections with token counts |
| `docker compose stats --no-stream` | About 767 MiB across containers, 278 MiB for the backend in one snapshot |

The initial localhost Ollama check found the server stopped. The real comparison reused cached Llama 3 weights via a temporary loopback-only process with cloud features disabled. The process was stopped afterward. It did not change the Compose provider.

### Limits and next phase

Measurements come from ten authored runbooks, twelve labelled retrieval queries, five authored investigation fixtures, and the owned demo. The model selects highlights from verified facts. Incomplete archives can cause abstention, and operational recommendations require human review. Phase 5 can expand the dashboard views using the existing APIs. [Workflow](AGENTIC_AI.md) · [RAG](RAG_PIPELINE.md) · [Measured evaluation](AI_EVALUATION.md)

## Phase 5 — Enterprise dashboard

Implemented nine deep-linkable pages with responsive navigation, API-backed telemetry, an interactive dependency graph, correlated incident filters, persisted AI workflow and report views, a read-only demo observer, measured evaluation tables, runbook search and system information. The latest UI pass corrected narrow chart labels, report-version selection during polling, retrieval mode naming and detector badges. Service score status follows the configured detector. Active correlated incident counts follow the persisted incident lifecycle.

From the repository root, start the demonstration with `DEMO_MODE=true docker compose up --build -d`. Open `http://127.0.0.1:5173` and stop with `docker compose stop`.

### Verification

- `.venv/bin/python -m pytest -q` passed 49 tests with six dependency warnings.
- `npm --prefix frontend run typecheck`, `npm --prefix frontend run build` and `docker compose config -q` passed. Vite reported a non-blocking React Flow module directive warning.
- The live regression sequence passed with `python3.11 scripts/verify_phase1.py`, `python3.11 scripts/verify_phase2.py`, `python3.11 -m scripts.verify_phase3` and `python3.11 -m scripts.verify_phase4`. The database incident ranked PostgreSQL first and retained its trace evidence after recovery. The investigation used deterministic reporting with hybrid retrieval and retained two report versions.
- The deployed browser check rendered all nine routes at 1440 px and 390 px, checked mobile horizontal overflow, and retrieved the PostgreSQL runbook from the live knowledge API.
- Chrome Playwright passed 12 tests in 1.3 minutes, including 10 API-fixture interaction tests and two live deployment checks. The live fault test observed the database fault, anomaly, PostgreSQL attribution, all eight completed workflow nodes, report-version selection, printable citations and confirmed recovery. The system endpoint rejected browser-facing POST with HTTP 405 and the original service fault endpoint rejected an Origin-bearing request with HTTP 403.

The [demo guide](DEMO_GUIDE.md) contains the exact browser test commands, local fault workflow and security controls. Live samples and trace availability follow existing retention. The lab uses terminal-only fault activation and reset. The benchmark page preserves the previous evaluation artifacts and their limitations. [Routes and screenshots](UI_DESIGN.md)

### Phase 5 topology follow-up

Independent MacBook verification recorded 11 of 12 Chrome tests passing. In the failing topology test the full-size canvas, controls and trace counts rendered, but the Gateway node stayed hidden. The controlled node builder omitted measured dimensions when it recreated nodes after data or selection changes. React Flow invalidated the previous measurements and handle bounds, leaving visibility dependent on initialization and ResizeObserver timing. A pre-fix run of the delayed-telemetry test passed, consistent with an intermittent failure.

An initial measurement-retention patch passed three of five repetitions. The other two rendered nodes without edges, which exposed the separate dependency on measured handle bounds. The final fix supplies both dimensions and handle coordinates with every node and fits once the viewport is initialized. The test deliberately releases telemetry after the graph first renders and checks that the node and both edges remain usable, then verifies selection, edge details and Fit View. The local Docker frontend was rebuilt. Backend tests passed again with 49 passes and six dependency warnings. TypeScript and Compose validation passed, and Vite built successfully in 1.05 seconds.

The final topology test passed all five isolated repetitions in 6.8 seconds. The full Chrome run passed all 12 tests in 1.4 minutes, including the deployed routes at desktop and mobile widths and the live database fault, investigation and recovery. The live test again verified HTTP 405 for POST to the system endpoint and HTTP 403 for an Origin-bearing fault activation.
