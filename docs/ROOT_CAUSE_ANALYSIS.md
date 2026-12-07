# Phase 3 root cause analysis

IncidentIQ attributes an incident when observed traces distinguish a local error or exclusive latency from symptoms upstream. A heuristic score orders the candidates. The score has no probability interpretation.

## Observed graph

An edge points from **caller to dependency**. The reverse direction describes how the dependency's failure can affect callers. NetworkX stores a directed graph. For HTTP, the parser follows the receiving server span to the sending client span and its caller server span. Direct cross-service server parent links are also accepted. For PostgreSQL, the inventory server span owns a database client span tagged with `db.system.name=postgresql`. A database span records the outcome experienced by its caller. No PostgreSQL server instrumentation is required.

Each observed edge reports calls in the sample, dependency errors, same-trace caller and dependency errors, nearest-rank p95 dependency span duration, last observed UTC timestamp, and up to eight trace IDs. These are trace-sample aggregates, distinct from Prometheus request totals. HTTP dependency duration measures the receiving span and excludes time outside that span. Known lab links appear as **configured** when the rolling trace sample lacks an observation. Configured links carry no measured traffic values and are excluded from grouping, diagnosis, and PageRank.

The poller queries a fixed list of Jaeger services every four seconds and deduplicates up to 240 traces over 75 seconds. Missing parents and unpaired outgoing HTTP clients mark a trace incomplete. Missing links stay unobserved. The graph reports incompleteness, source availability and whether observed edges contain a cycle. Propagation paths use bounded simple paths from abnormal links in a single trace, without combining unrelated edges across traces.

## Evidence and grouping

A local service error is a failed server span marked with a generic local-origin attribute. A propagated error has observable evidence at an outbound dependency. A failing PostgreSQL client span can identify a database query as the observed error location. Fault scenario IDs never enter spans, logs, model features or ranking inputs.

Two service incidents can be linked if their detections occurred within 30 seconds and a trace near both observations contains an abnormal directed path between them. The path must carry same-trace errors or a caller and dependency both above the configured slow threshold. A healthy coincident trace or timing alone cannot group incidents. Connected memberships are combined transitively. When existing groups merge, the earliest identifier is canonical and former identifiers resolve to it. Per-service incident IDs remain intact.

An investigation stores linked incidents, UTC times, metrics and anomaly scores, up to 18 normalized traces, up to 24 matching request logs, ranked candidates and cited evidence in SQLite. It uses up to 25 seconds of pre-confirmation history and 20 seconds after the earliest confirmed observation. Recovery follows the member incidents. The archive preserves the last live diagnosis at recovery and retains the latest 100 recovered investigations. The archived spans and logs remain readable after Jaeger and service log buffers expire.

## Ranking

The error-rate baseline sorts by maximum observed 5xx ratio during the investigation horizon. The anomaly baseline sorts by maximum Phase 2 score in that horizon, using the incident's detector (threshold for current experiments). These baselines have three candidates because PostgreSQL has no Phase 2 HTTP metric or anomaly score.

The graph baseline runs personalized PageRank on failure-carrying edges directed toward dependencies. It solves `p = 0.85 Pᵀp + 0.15 r` with outgoing transitions uniform over observed abnormal dependencies. The restart vector `r` is uniform over services with observed anomaly onsets and also receives dangling-node mass. It can consider PostgreSQL when there's a traversable observed failure graph. It abstains when the graph provides no failure edge.

The hybrid compares four candidates, including PostgreSQL. Defaults in `RankingConfig` give the following additive components:

| Feature | Contribution |
| --- | --- |
| Local error | +5 when an explicit local error or failed database span is observed |
| Exclusive latency | +4 for a successful span in a complete trace whose duration minus its direct outbound client durations reaches 100 ms |
| Anomaly severity | +1 × min(maximum Phase 2 score, 5) / 5 |
| Relative onset | +0.5 / (1 + seconds after earliest observed metric onset / 5) |
| Upstream propagation | +1 if a trace contains a failure-carrying path from an upstream node |
| Healthy dependency evidence | +0.5 when the candidate has its own local signal and a successful, non-slow outgoing dependency was observed in the episode |
| Abnormal downstream evidence | −2 when an outgoing dependency carries an error or sustained latency with the caller |

The hybrid attributes a cause only if its leading candidate has direct local-error or exclusive-latency evidence and exceeds the runner-up by at least 0.75 score units. Otherwise it returns insufficient evidence with the available candidates. Evidence records reference actual trace and span IDs, structured logs, Phase 2 samples and incident IDs. The UI exposes supporting and contradictory evidence separately. The thresholds and weights can be configured with the backend's `INCIDENTIQ_RCA_CONFIG` JSON environment setting. Configuration stays fixed through each benchmark run.

## Owned demo fault controls

All routes require `DEMO_MODE=true` at container creation, bind to loopback via Compose, require `X-IncidentIQ-Demo: 1`, reject browser origins, and expire within the submitted 1–120 second duration. Reset clears the fault immediately. One scenario per service can be active.

| Scenario | Host port | Observed mechanism |
| --- | ---: | --- |
| `gateway_error` | 8010 | Gateway returns 503 locally |
| `orders_error` | 8012 | Orders returns 503 locally |
| `inventory_error` | 8011 | Inventory returns 503 locally |
| `inventory_latency` | 8011 | Inventory waits 350 ms before reading stock, then returns HTTP 200 |
| `database_query_error` | 8011 | PostgreSQL executes a read-only expression that returns an ordinary division error |

## RCAEval scope

RCAEval's code repository lists an MIT license. The Zenodo v2 source dataset is CC BY 4.0. The Parquet mirror currently lists MIT, so Phase 6 should preserve attribution to the original dataset and pin an explicit version when selecting cases. [Code repository](https://github.com/phamquiluan/RCAEval) · [Zenodo v2 dataset](https://zenodo.org/records/14590730) · [Parquet mirror](https://huggingface.co/datasets/phamquiluan/RCAEval)

The upstream full benchmark recommends Ubuntu, eight cores, 16 GB RAM and about 50 GB of disk. The current README targets Python 3.14 and also lists 3.12 and 3.13, outside IncidentIQ's 3.11 environment. A per-case Parquet download would avoid the 1.2 GB compressed RE2-OB archive. [Upstream prerequisites](https://github.com/phamquiluan/RCAEval#prerequisites) · [Archive metadata](https://zenodo.org/records/14590730)

Full benchmarking is deferred to Phase 6. The adapter needs to translate flat trace/span/parent IDs, timings and status codes into normalized spans, derive null-aware service metrics from dataset-specific columns, and replace the lab-only component allowlist and local-origin attribute. Cases missing a signal should retain the same abstention rules. RE2-OB or RE3-OB with a trace-bearing case selected by a pinned manifest is a suitable compatibility target. No RCAEval cases were executed and there are no external benchmark scores. [Case schema and coverage](https://huggingface.co/datasets/phamquiluan/RCAEval#layout)

## Limits

The demo has three HTTP services and one database. It uses sequential calls and one generator, so exclusive latency subtracts direct client durations and does not reconstruct overlapping critical paths. The graph shows observed traffic within a bounded sample. Error co-occurrence and temporal order narrow a hypothesis but cannot prove causation in arbitrary fan-out or concurrent faults. Local-origin attributes are available in this demo and may be absent in another system. A gap in evidence can reduce coverage. Each held-out scenario appears once, so per-scenario scores describe individual cases.

## Example from the rebuilt stack

The live smoke test observed three directed edges from 97 sampled traces before injection. A synthetic database query failure changed checkout from HTTP 200 to HTTP 503. Investigation `8d959fc5-c2ea-483e-bd26-8b649ddafa17` grouped gateway, orders and inventory and ranked PostgreSQL first with a heuristic score of 6.0. Trace `e8e22d01bfd0f7916ca0f8a56b3e5299` contained the failed database span `ff3963544590f8cc`. The observed caller-to-dependency path was gateway → orders → inventory → PostgreSQL. The score combined 5.0 units for direct query-error evidence with 1.0 for the linked upstream path. After reset, checkout returned HTTP 200 and the three original service incident IDs and saved evidence remained on the recovered investigation. [Open the local archive](http://127.0.0.1:8000/api/rca/incidents/8d959fc5-c2ea-483e-bd26-8b649ddafa17)
