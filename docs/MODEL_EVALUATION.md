# Phase 2 model evaluation

## Experiment procedure

The dataset comes from Prometheus during real traffic through the local demo. The checkout workload is synthetic and the inventory fault is controlled. Training, validation and test are separate chronological runs. The collector writes service windows to `telemetry/` and UTC fault/reset timestamp brackets to `ground_truth/`. No ground-truth files are mounted into the detection worker.

The collector waits at least 30 seconds between runs, so the next run's first raw Prometheus window cannot reuse the preceding run's raw samples. The feature window starts empty in every run. Features use only that run's current and earlier aligned observations, with no interpolation or fill. The feature vectors within one run are correlated due to overlapping windows.

The Isolation Forest uses seed 42, 64 trees by default and up to 128 healthy vectors per tree. It sees healthy training vectors only. Validation is used to select the cutoff that maximizes sample F1 on eligible healthy and fault windows, with fewer false positives as the first tiebreaker and a higher cutoff as the second. All final comparisons score the same held-out runs. Statistical thresholds are specified in code or detector configuration.

## What the metrics mean

- A **sample** is one service at one five-second timestamp. Eligible observations have complete causal features. Positive timestamps fall between successful fault activation and the start of reset for services affected by the simulated scenario. The uncertain control intervals and the 30-second post-reset raw-window washout are excluded from sample classification. Pre-fault observations and samples after the washout are negatives. Precision is the fraction of alerts that are positive. Recall is the fraction of positives alerted. F1 is their harmonic mean. False-positive rate divides false positives by all eligible negatives. An undefined ratio is shown as a dash.
- An **incident-level result** counts a fault run as detected when any affected service opens a new consecutive anomaly sequence between fault onset and 30 seconds after reset. The comparison uses the same confirmation and recovery rules as the worker. Detection latency is the first confirmed sample's timestamp minus the fault activation response timestamp. The median is over detected runs. Live wall-clock notification also includes worker polling and query latency.
- **Inference latency** times one method's scoring call for one eligible feature vector, including each method's Python result construction. It excludes feature construction, storage, HTTP and polling. The report gives p50 and p95 on the host Python process.
- The evaluation reports missing telemetry, feature warmup, eligible classes and excluded transition counts separately. The last three apply after checking observation availability in that order.

A shared model pools the three services. A single steady traffic shape and a single controlled failure scenario limit the conclusions. Separate per-service models would each have few, overlapping training windows. A model trained on healthy telemetry with zero errors can have little opportunity to learn useful tree splits on the error-rate feature. Fault observations also reflect simultaneous changes in the latency histogram. Apparent sample counts therefore overstate the number of independent observations.

## Measured results from seed 42

Collected December 7, 2026, 08:17:10–08:32:20 UTC on the Apple Silicon local lab. Artifact `iforest-v1-6d4a04f6fcb334ef` used scikit-learn 1.7.2, 64 trees, 87 training vectors per tree, and a validation-calibrated threshold of 0.4774081631970832. The seeded repeat reproduced the estimator SHA-256 `0a6c6ccd904281564c8f5ea508f74b7bfcb9d070a0b89f5d65d8ddae620ba780`. The generated JSON report is available locally at `.incidentiq/artifacts/evaluation.json` and through `GET /api/evaluations`.

| Split | Runs | Observations | Missing | Warmup | Excluded transitions | Eligible healthy | Eligible fault |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 1 | 99 | 0 | 12 | 0 | 87 | 0 |
| Validation | 2 | 144 | 0 | 24 | 36 | 48 | 36 |
| Test | 3 | 216 | 0 | 36 | 54 | 72 | 54 |

| Method | TP / FP / TN / FN | Precision | Recall | F1 | False-positive rate |
| --- | --- | ---: | ---: | ---: | ---: |
| Threshold | 52 / 0 / 72 / 2 | 100.0% | 96.3% | 98.1% | 0.0% |
| Rolling Z-score | 22 / 0 / 72 / 32 | 100.0% | 40.7% | 57.9% | 0.0% |
| EWMA | 18 / 0 / 72 / 36 | 100.0% | 33.3% | 50.0% | 0.0% |
| Isolation Forest | 51 / 32 / 40 / 3 | 61.4% | 94.4% | 74.5% | 44.4% |

| Method | Detected runs | Median detection delay | Inference p50 | Inference p95 |
| --- | ---: | ---: | ---: | ---: |
| Threshold | 3/3 | 9.64 s | 0.0010 ms | 0.0014 ms |
| Rolling Z-score | 3/3 | 9.64 s | 0.0397 ms | 0.0450 ms |
| EWMA | 3/3 | 9.64 s | 0.0400 ms | 0.0450 ms |
| Isolation Forest | 3/3 | 9.64 s | 0.8098 ms | 0.8590 ms |

Each method scored 180 complete held-out vectors for the latency measurement. This includes 54 transition vectors excluded from the confusion matrix. For each method, the three confirmed detection delays were 9.54, 9.64 and 9.83 seconds.

The fixed threshold had the highest sample F1 for this sustained HTTP 503 scenario. Z-score and EWMA confirmed the initial shifts in all three runs, while their short rolling references adapted and flagged fewer later fault samples. Isolation Forest caught 51 of 54 eligible fault samples and also marked 32 of 72 eligible healthy samples abnormal. Three fault runs and correlated windows give too little evidence for a reliable estimate on new workloads. The threshold remains the default incident policy, and the other detectors are available for live comparison.

## Phase 3 local RCA evaluation

The Phase 2 dataset and detector policy were preserved. The RCA collector performs two development trials, two validation trials, then a seed-shuffled test of one trial for each of the five local fault scenarios plus a healthy control. Runs require healthy threshold observations and no active incidents before injection. The driver waits at least 55 seconds after reset so the 30-second Prometheus lookback and 25-second pre-confirmation evidence allowance cannot include the previous fault. Ranking weights were fixed before held-out capture. The two pilot runs started before adding this readiness and washout gate and were excluded from the final benchmark.

The driver observes live investigation snapshots for 28 seconds per trial and writes each set separately from its expected cause. Evaluation uses the first ranked snapshot per method containing the entry service gateway. This rule applies to every fault independently of ground truth. The healthy control looks for any attribution. An eligible sample here is a **whole fault trial**, distinct from a Phase 2 service window.

- Top-1, Top-3 and MRR use all held-out faults as the denominator. A missing candidate or abstention contributes zero to MRR.
- Coverage is the fraction with an attribution. Incorrect attribution is the fraction of all faults with a wrong top candidate, and insufficiency is the fraction with no attribution.
- Localisation latency is the time from successful fault activation acknowledgement to the first captured ranked snapshot, reported only when its top candidate is correct. Polling and collection delay are included.
- Error-rate and anomaly baselines have at most three HTTP-service candidates. Graph and hybrid can include PostgreSQL, making four. Top-3 is consequently a weak discriminator, and a baseline omitting PostgreSQL cannot localise a database fault.

[Phase 3 graph, ranking and limitations](ROOT_CAUSE_ANALYSIS.md)

### Measured local results

Seed 42 produced ten trials on December 7, 2026. The recorded evidence contains 31 investigation snapshots, including 17 from the held-out fault trials. Replaying the normalized traces, metrics, logs, and member incidents reproduced every saved method's scores, order, and attribution status.

| Method | Top-1 | Top-3 | MRR | Coverage | Incorrect attribution | Insufficient evidence | Median correct Top-1 delay |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Highest error rate | 1/5 | 3/5 | 0.367 | 4/5 | 3/5 | 1/5 | 18.14 s |
| Highest anomaly score | 1/5 | 4/5 | 0.467 | 5/5 | 4/5 | 0/5 | 18.14 s |
| Graph PageRank | 3/5 | 4/5 | 0.700 | 4/5 | 1/5 | 1/5 | 14.10 s |
| Hybrid | 5/5 | 5/5 | 1.000 | 5/5 | 0/5 | 0/5 | 16.11 s |

| Scenario | Expected | Error-rate #1 | Anomaly #1 | PageRank #1 | Hybrid #1 | Hybrid delay |
| --- | --- | --- | --- | --- | --- | ---: |
| Inventory latency | inventory | — | gateway | inventory | inventory | 12.47 s |
| Orders local error | orders | gateway | gateway | orders | orders | 14.10 s |
| Inventory local error | inventory | gateway | gateway | inventory | inventory | 16.11 s |
| Database query error | postgres | gateway | gateway | inventory | postgres | 16.17 s |
| Gateway local error | gateway | gateway | gateway | — | gateway | 18.14 s |

All methods made zero attributions in the one healthy control. The graph baseline had no failed dependency edge for the gateway-local case. In the database case it placed PostgreSQL second, while the hybrid identified the failed database client span as local evidence for that query. The hybrid's five correct results come from five faults in a single topology. Independent workloads, simultaneous failures, and externally sourced traces may behave differently. The latency medians cover different subsets of correctly localized cases and should not be read as a speed comparison across identical inputs.

The machine-readable result is in the local ignored directory `evaluation/data/phase3-final42/results.json`. RCAEval was researched and deferred. [Compatibility and blockers](ROOT_CAUSE_ANALYSIS.md#rcaeval-scope)

## Phase 4 retrieval and investigation

The Phase 2 and Phase 3 measurements above retain their original protocols and results. Phase 4 runs a separate fixed set of twelve retrieval questions, five authored investigation fixtures, four invalid draft checks, and two real local model-assisted comparisons. The live investigation smoke uses an independently observed local database failure. [Phase 4 methods and measured results](AI_EVALUATION.md)

## Phase 6 protocols and results

The Phase 6 common detector protocol compares confirmed alert states on independent diverse runs. The local RCA recapture adds workload variation and evidence ablations. A separate RCAEval RE1-OB metrics subset provides an external comparison. The historical numbers above retain their respective original measurement definitions. [Full Phase 6 benchmark report](FINAL_BENCHMARKS.md)
